"""Recovery across worker restarts, with real local storage and a fake Docker runtime."""

from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from hpc_mcp import client, environments, remote_storage, ssh_jobs, worker


class SavedJobTests(unittest.TestCase):
    job_id = "00000000-0000-4000-8000-000000000004"
    native_id = "a" * 64
    env_id = "e" * 64

    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.directory = self.root / "jobs" / self.job_id
        self.work = self.directory / "work"
        self.path = self.directory / "result.json"
        self.storage = remote_storage.RemoteStorage(
            self.root, worker.ARTIFACT_REFERENCE, worker.MAX_REFERENCED_OUTPUT_BYTES,
        )
        self.runtime = Mock()
        self.runtime.select.return_value = dict(route="docker", image_id="img", environment_id=self.env_id,
                                                r_version="4.5.2")
        self.runtime.create_container.return_value = self.native_id
        self.runtime.docker_output.side_effect = self.docker
        self.starts = self.removals = 0
        source = self.root / "run.R"
        source.write_bytes(b"# synthetic fixture\n")
        manifest = {
            "version": worker.JOB_VERSION, "runtime": "rscript", "entrypoint": source.name, "argv": [],
            "inputs": [{"path": source.name, "sha256": worker.digest(source.read_bytes())}],
            "outputs": ["summary.json"], "output_mode": "reference",
            "resources": {"cpus": 1, "memory_mib": 512, "wall_time_seconds": 10},
        }
        self.body = dict(job=client.prepare_manifest(self.root, manifest, "ssh-r"),
                         name="test", expected_environment_id=self.env_id, lock={})
        jobs = self.restart()
        self.container = {
            "Id": self.native_id, "Name": "/" + jobs.name(self.job_id), "Image": "img", "RestartCount": 0,
            "Config": {"Labels": {ssh_jobs.REQUEST_LABEL: self.job_id, ssh_jobs.SCOPE_LABEL: jobs.scope}},
            "State": {"Running": False, "Status": "created", "StartedAt": "0001-01-01"},
        }
        self.assertEqual(jobs.submit(self.job_id, self.body)["state"], "submitted")
        # Simulate a client interruption after result persistence but before cleanup.
        with patch.object(jobs, "cleanup"):
            self.saved = jobs.status(self.job_id)
        self.assertEqual(self.saved["state"], "succeeded")
        item, = self.saved["receipt"]["artifacts"]
        self.object = self.root / "objects" / item["sha256"]

    def restart(self):
        return ssh_jobs.SSHJobs(self.runtime, self.storage, worker.stage_job, worker.job_receipt, worker.atomic_json)

    def docker(self, command, operation, *args):
        self.assertEqual(command, "container")
        if operation == "ls":
            return self.native_id if "--all" in args else ""
        if operation == "inspect":
            return json.dumps(self.container)
        if operation == "start":
            self.starts += 1
            (self.work / "summary.json").write_bytes(b"{}")
            self.container["State"].update(Status="exited", ExitCode=0, StartedAt=worker.timestamp(),
                                           FinishedAt=worker.timestamp())
            return self.native_id
        if operation == "rm":
            self.assertEqual(args, (self.native_id,))
            self.removals += 1
            return self.native_id
        self.fail(f"Unexpected operation {operation}")

    def test_recover_once(self):
        self.assertEqual(self.restart().submit(self.job_id, self.body), self.saved)
        self.assertFalse(self.work.exists())
        self.assertEqual(self.restart().status(self.job_id), self.saved)
        self.assertEqual((self.starts, self.removals), (1, 1))
        self.runtime.create_container.assert_called_once()

    def assert_rejected(self):
        original = self.path.read_bytes()
        with self.assertRaises(ValueError):
            self.restart().status(self.job_id)
        with self.assertRaises(ValueError):
            self.restart().submit(self.job_id, self.body)
        self.assertEqual((self.starts, self.removals), (1, 0))
        self.assertEqual((self.work / "summary.json").read_bytes(), b"{}")
        self.assertEqual(self.path.read_bytes(), original)

    def test_saved_result_must_match_intent(self):
        for key in ("job_id", "manifest_sha256", "native_id", "environment_id"):
            with self.subTest(key=key):
                result = deepcopy(self.saved)
                result[key] = "b" * 64
                if key in result["receipt"]:
                    result["receipt"][key] = result[key]
                worker.atomic_json(self.path, result)
                self.assert_rejected()

    def test_manifest_changed_on_disk(self):
        path = self.directory / "intent.json"
        intent = ssh_jobs.read_record(path)
        intent["manifest"]["argv"].append("changed")
        worker.atomic_json(path, intent)
        self.assert_rejected()

    def test_inconsistent_saved_outputs(self):
        for change in ("omitted", "wrong_path", "reference", "size", "exit", "state", "version"):
            with self.subTest(change=change):
                result = deepcopy(self.saved)
                receipt = result["receipt"]
                item = receipt["artifacts"][0]
                if change == "omitted":
                    receipt["artifacts"].clear()
                elif change == "wrong_path":
                    item["path"] = "wrong.json"
                elif change == "reference":
                    item["reference"] = worker.ARTIFACT_REFERENCE + "0" * 64
                elif change == "size":
                    item["size_bytes"] += 1
                elif change == "exit":
                    result["native_exit_code"] = receipt["exit_code"] = 7
                elif change == "state":
                    result["state"] = "active"
                else:
                    receipt["runtime_version"] = "4.5.1"
                worker.atomic_json(self.path, result)
                self.assert_rejected()

    def test_unavailable_object_preserves_work(self):
        self.object.unlink()
        self.assert_rejected()
        self.object.write_bytes(b"[]")
        self.assert_rejected()

    def test_reference_to_another_valid_object(self):
        other = self.root / "other.json"
        other.write_bytes(b"[]")
        item = self.storage.store(self.root, other.name)
        self.saved["receipt"]["artifacts"][0]["reference"] = item["reference"]
        worker.atomic_json(self.path, self.saved)
        self.assert_rejected()

    def replace_artifact(self):
        other = self.root / "other.json"
        other.write_bytes(b"[]")
        replacement = self.storage.store(self.root, other.name)
        self.saved["receipt"]["artifacts"] = [{**replacement, "path": "summary.json"}]
        worker.atomic_json(self.path, self.saved)

    def test_complete_artifact_swap_preserves_original_output(self):
        self.replace_artifact()
        self.assert_rejected()

    def test_false_absence_preserves_original_output(self):
        self.saved["state"] = self.saved["receipt"]["status"] = "missing_outputs"
        self.saved["receipt"].update(artifacts=[], unavailable_outputs=["summary.json"])
        worker.atomic_json(self.path, self.saved)
        self.assert_rejected()

    def test_oversized_output_is_unavailable(self):
        self.path.unlink()
        with (self.work / "summary.json").open("wb") as stream:
            stream.truncate(worker.MAX_REFERENCED_OUTPUT_BYTES + 1)
        result = self.restart().status(self.job_id)
        self.assertEqual(result["state"], "missing_outputs")
        self.assertEqual(result["receipt"]["unavailable_outputs"], ["summary.json"])
        self.assertEqual(result["receipt"]["artifacts"], [])
        self.assertEqual(self.restart().status(self.job_id), result)

    def test_complete_artifact_swap_after_cleanup(self):
        self.assertEqual(self.restart().status(self.job_id), self.saved)
        self.assertFalse(self.work.exists())
        self.replace_artifact()
        with self.assertRaises(ValueError):
            self.restart().status(self.job_id)
        with self.assertRaises(ValueError):
            self.restart().submit(self.job_id, self.body)
        self.assertEqual(self.object.read_bytes(), b"{}")
        self.assertEqual((self.starts, self.removals), (1, 1))

    def test_changed_working_output_is_not_removed(self):
        (self.work / "summary.json").write_bytes(b"[]")
        with self.assertRaises(ValueError):
            self.restart().status(self.job_id)
        self.assertEqual((self.work / "summary.json").read_bytes(), b"[]")
        self.assertEqual((self.starts, self.removals), (1, 0))

    def test_checksum_write_failure_preserves_work(self):
        jobs = self.restart()
        jobs.persist = Mock(side_effect=OSError("simulated storage interruption"))
        with self.assertRaises(OSError):
            jobs.status(self.job_id)
        self.assertEqual((self.work / "summary.json").read_bytes(), b"{}")
        self.assertEqual((self.starts, self.removals), (1, 0))
        self.assertEqual(self.restart().status(self.job_id), self.saved)
        binding = ssh_jobs.read_record(self.directory / "result-checksum.json")
        self.assertEqual(binding, {"sha256": worker.digest(worker.canonical(self.saved))})
        self.assertEqual((self.starts, self.removals), (1, 1))

    def test_missing_checksum_and_original_cannot_prove_ownership(self):
        self.assertEqual(self.restart().status(self.job_id), self.saved)
        (self.directory / "result-checksum.json").unlink()
        with self.assertRaisesRegex(ValueError, "original output"):
            self.restart().status(self.job_id)
        self.assertEqual(self.object.read_bytes(), b"{}")
        self.assertEqual((self.starts, self.removals), (1, 1))

    def test_invalid_container_record_is_not_a_missing_ack(self):
        worker.atomic_json(self.directory / "container.json", {"native_id": None})
        self.assert_rejected()

    def test_cleanup_interrupted_after_removing_container(self):
        self.runtime.docker_output.side_effect = None
        self.runtime.docker_output.return_value = ""
        self.assertEqual(self.restart().status(self.job_id), self.saved)
        self.assertFalse(self.work.exists())
        self.assertEqual((self.starts, self.removals), (1, 0))

    def test_missing_ack_requires_matching_container_before_cleanup(self):
        (self.directory / "container.json").unlink()
        self.container["Config"]["Labels"][ssh_jobs.REQUEST_LABEL] = "other"
        self.assert_rejected()
        self.container["Config"]["Labels"][ssh_jobs.REQUEST_LABEL] = self.job_id
        self.assertEqual(self.restart().status(self.job_id), self.saved)
        self.assertEqual((self.starts, self.removals), (1, 1))

    def test_existing_container_must_confirm_the_saved_exit(self):
        self.container["State"]["ExitCode"] = 7
        self.assert_rejected()
        (self.directory / "container.json").unlink()
        self.assert_rejected()

    def test_existing_container_must_match_the_request(self):
        self.container["Config"]["Labels"][ssh_jobs.REQUEST_LABEL] = "other"
        self.assert_rejected()

    def test_fresh_invalid_result_is_not_persisted_or_cleaned(self):
        self.path.unlink()
        jobs = self.restart()
        receipt = deepcopy(self.saved["receipt"])
        receipt["artifacts"].clear()
        jobs.receipt = Mock(return_value=receipt)
        with self.assertRaises(ValueError):
            jobs.status(self.job_id)
        self.assertFalse(self.path.exists())
        self.assertTrue(self.work.is_dir())
        self.assertEqual((self.starts, self.removals), (1, 0))

    def test_terminal_failure_and_missing_outputs_remain_readable(self):
        self.path.unlink()
        (self.work / "summary.json").unlink()
        for code, expected in ((7, "failed"), (0, "missing_outputs")):
            with self.subTest(code=code):
                self.container["State"]["ExitCode"] = code
                jobs = self.restart()
                with patch.object(jobs, "cleanup"):
                    result = jobs.status(self.job_id)
                    self.assertEqual(jobs.status(self.job_id), result)
                self.assertEqual(result["state"], expected)
                self.assertEqual(result["receipt"]["unavailable_outputs"], ["summary.json"])
                self.path.unlink()

    def test_standalone_source_after_cleanup(self):
        self.assertEqual(self.restart().status(self.job_id), self.saved)
        with patch.dict(os.environ, {environments.DATA_ROOT: str(self.root)}, clear=True):
            source = environments.remote_source("ssh_status", job_id=self.job_id)
        result = subprocess.run([sys.executable, "-I", "-B", "-"], input=source, env={"PATH": ""},
                                capture_output=True, timeout=10, check=True)
        self.assertEqual(json.loads(result.stdout), {"result": self.saved})
