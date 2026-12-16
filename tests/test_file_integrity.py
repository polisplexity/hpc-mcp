"""Check file boundaries on Linux with real storage and local stand-ins for SSH."""

import base64
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from hpc_mcp import client, environments, remote_storage, worker


INLINE = 256 * 1024
REFERENCED = 32 * 1024 * 1024


def inline(name, data):
    return {"path": name, "base64": base64.b64encode(data).decode("ascii"),
            "sha256": sha256(data).hexdigest(), "size_bytes": len(data)}


def interrupt_copy(source, limit, destination):
    destination.write(source.read(2))
    raise InterruptedError("simulated interruption")


class FileIntegrityTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.work = self.root / "work"
        self.downloads = self.root / "downloads"
        self.objects = self.root / "objects"
        self.dataset = self.root / "datasets" / "input.bin"
        for folder in (self.work, self.downloads, self.dataset.parent):
            folder.mkdir()
        self.storage = remote_storage.RemoteStorage(
            self.root, worker.ARTIFACT_REFERENCE, worker.MAX_REFERENCED_OUTPUT_BYTES,
        )
        # Run the generated worker locally. No SSH executable or operator profile is used.
        env = patch.dict(os.environ, {environments.DATA_ROOT: str(self.root),
                                      environments.DOWNLOAD_ROOT: str(self.downloads)}, clear=True)
        transport = patch.object(client, "ssh_python", return_value=[sys.executable, "-I", "-B", "-"])
        for mock in (env, transport):
            mock.start()
            self.addCleanup(mock.stop)

    def input_item(self, data):
        return {"path": "staged.bin", "source": self.dataset.name,
                "size_bytes": len(data), "sha256": sha256(data).hexdigest()}

    def manifest(self, item):
        return {
            "version": worker.JOB_VERSION, "runtime": "rscript", "entrypoint": "job.R",
            "argv": [], "inputs": [{"path": "job.R", "sha256": sha256(b"").hexdigest()}, item],
            "outputs": ["result.bin"], "output_mode": "reference",
            "resources": {"cpus": 1, "memory_mib": 128, "wall_time_seconds": 10},
        }

    def reference_receipt(self, manifest, code=0, timed_out=False):
        now = worker.timestamp()
        receipt = worker.job_receipt(self.work, manifest, "ssh-r", "job", "a" * 64, "4.5.2",
                                     now, now, code, timed_out, self.storage.store)
        client.verify_receipt(receipt, {"manifest": manifest, "profile": "ssh-r"})
        return receipt

    def test_inline_input_and_output_limits(self):
        path = self.work / "data.bin"
        for size in (0, 1, INLINE, INLINE + 1):
            with self.subTest(size=size):
                data = b"x" * size
                path.write_bytes(data)
                expected = inline(path.name, data)
                files = {path.name: expected["base64"]}
                if size <= INLINE:
                    self.assertEqual(worker.read_file(self.work, path.name), data)
                    self.assertEqual(worker.checked_inline_input(expected, files), data)
                    self.assertEqual(worker.artifact(self.work, path.name), expected)
                else:
                    with self.assertRaises(ValueError):
                        worker.read_file(self.work, path.name)
                    with self.assertRaises(ValueError):
                        worker.checked_inline_input(expected, files)
                    self.assertIsNone(worker.artifact(self.work, path.name))

    def test_receipt_rejects_invalid_inline_sizes(self):
        job = client.prepare(Path(__file__).resolve().parents[1], "cases/portable-python/job.json", "local")
        (self.work / "result.json").write_bytes(b"")
        now = worker.timestamp()
        receipt = worker.job_receipt(self.work, job["manifest"], "local", "job", "1", "3", now, now, 0, False)
        for name in ("result.json", "stdout"):
            for data, size in ((b"", 0), (b"x" * INLINE, INLINE), (b"x" * (INLINE + 1), INLINE + 1),
                               (b"", False), (b"x", True), (b"x", 1.0), (b"x", 2)):
                with self.subTest(name=name, size=size):
                    item = {**inline(name, data), "size_bytes": size}
                    if name == "stdout":
                        candidate = {**receipt, "logs": {**receipt["logs"], name: item}}
                    else:
                        candidate = {**receipt, "artifacts": [item]}
                    if type(size) is int and size == len(data) and size <= INLINE:
                        client.verify_receipt(candidate, job)
                    else:
                        with self.assertRaises(RuntimeError):
                            client.verify_receipt(candidate, job)
        with self.assertRaises(RuntimeError):
            client.verify_receipt({**receipt, "logs": {"stdout": False, "stderr": None}}, job)

    def test_stage_store_verify_and_fetch_at_limits(self):
        for size in (0, REFERENCED):
            with self.subTest(size=size):
                data = b"a" * size
                item = self.input_item(data)
                manifest = self.manifest(item)
                self.dataset.write_bytes(data)
                worker.stage_job(self.work, manifest, {"job.R": ""}, self.storage.stage, profile="ssh-r")
                staged = self.work / item["path"]
                self.assertEqual(staged.read_bytes(), data)
                staged.rename(self.work / "result.bin")
                receipt = self.reference_receipt(manifest)
                self.assertEqual(receipt["status"], "succeeded")
                saved, = receipt["artifacts"]
                (self.work / "result.bin").unlink()
                digest = item["sha256"]
                reference = worker.ARTIFACT_REFERENCE + digest
                expected = {"size_bytes": size, "sha256": digest, "reference": reference}
                self.assertEqual(saved, {**expected, "path": "result.bin"})
                self.assertEqual(environments.verify_artifact(reference), {**expected, "verified": True})
                self.assertEqual(environments.fetch_artifact(reference),
                                 {**expected, "verified": True, "filename": digest})
                self.assertEqual((self.downloads / digest).read_bytes(), data)

    def test_incomplete_jobs_publish_no_references(self):
        manifest = self.manifest(self.input_item(b""))
        path = self.work / "result.bin"
        path.write_bytes(b"partial")
        for code, timeout, status in ((7, False, "failed"), (-9, True, "timed_out"), (0, False, "missing_outputs")):
            with self.subTest(status=status):
                if status == "missing_outputs":
                    with path.open("wb") as target:
                        target.truncate(REFERENCED + 1)
                receipt = self.reference_receipt(manifest, code, timeout)
                self.assertEqual(receipt["status"], status)
                self.assertEqual(receipt["artifacts"], [])
                self.assertEqual(receipt["unavailable_outputs"], ["result.bin"])
                self.assertFalse(self.objects.exists() and list(self.objects.iterdir()))

    def test_one_byte_above_reference_limit(self):
        data = b"x" * (REFERENCED + 1)
        item = self.input_item(data)
        self.dataset.write_bytes(data)
        with self.assertRaises(ValueError):
            worker.stage_job(self.work, self.manifest(item), {"job.R": ""}, self.storage.stage, profile="ssh-r")
        self.assertEqual(list(self.work.iterdir()), [])
        self.assertIsNone(self.storage.store(self.dataset.parent, self.dataset.name))
        self.assertFalse(self.objects.exists() and list(self.objects.iterdir()))
        self.objects.mkdir(exist_ok=True)
        self.dataset.rename(self.objects / item["sha256"])
        reference = worker.ARTIFACT_REFERENCE + item["sha256"]
        with self.assertRaises(ValueError):
            self.storage.verify(reference)
        with patch.object(subprocess, "run", side_effect=lambda *args, **kw: kw["stdout"].write(data)):
            with self.assertRaises(ValueError):
                environments.fetch_artifact(reference)
        self.assertEqual(list(self.downloads.iterdir()), [])

    def test_invalid_node_input_never_appears_at_destination(self):
        item = self.input_item(b"full")
        for data in (b"ful", b"fall"):
            with self.subTest(data=data):
                self.dataset.write_bytes(data)
                with self.assertRaises(ValueError):
                    self.storage.stage(item, self.work / item["path"])
                self.assertEqual(list(self.work.iterdir()), [])

    def test_interrupted_copies_leave_no_partial_files(self):
        item = self.input_item(b"full")
        self.dataset.write_bytes(b"full")
        with patch.object(remote_storage, "hash_stream", side_effect=interrupt_copy):
            with self.assertRaises(ValueError):
                self.storage.stage(item, self.work / item["path"])
            with self.assertRaises(InterruptedError):
                self.storage.store(self.dataset.parent, self.dataset.name)
        self.assertEqual(list(self.objects.iterdir()), [])
        self.assertEqual(list(self.work.iterdir()), [])

    def test_staging_preserves_an_existing_input(self):
        item = self.input_item(b"new")
        self.dataset.write_bytes(b"new")
        destination = self.work / item["path"]
        destination.write_bytes(b"original")
        with self.assertRaises(ValueError):
            self.storage.stage(item, destination)
        self.assertEqual(destination.read_bytes(), b"original")
        self.assertEqual(list(self.work.iterdir()), [destination])

    def test_invalid_verification_metadata(self):
        digest = sha256(b"data").hexdigest()
        reference = worker.ARTIFACT_REFERENCE + digest
        result = {"verified": True, "reference": reference, "sha256": digest}
        for size in (None, False, True, 1.0, -1, REFERENCED + 1):
            reply = result if size is None else {**result, "size_bytes": size}
            with self.subTest(size=size), patch.object(environments, "request", return_value=reply):
                with self.assertRaises(RuntimeError):
                    environments.verify_artifact(reference)
        for key, value in (("sha256", "0" * 64), ("reference", reference + "0"), ("verified", 1)):
            reply = {**result, "size_bytes": 4, key: value}
            with self.subTest(field=key), patch.object(environments, "request", return_value=reply):
                with self.assertRaises(RuntimeError):
                    environments.verify_artifact(reference)

    def test_duplicate_publications_preserve_valid_files(self):
        self.dataset.write_bytes(b"data")
        saved = self.storage.store(self.dataset.parent, self.dataset.name)
        original = self.objects / saved["sha256"]
        local = self.downloads / saved["sha256"]
        fetched = environments.fetch_artifact(saved["reference"])
        inodes = original.stat().st_ino, local.stat().st_ino
        self.assertEqual(self.storage.store(self.dataset.parent, self.dataset.name), saved)
        self.assertEqual(environments.fetch_artifact(saved["reference"]), fetched)
        self.assertEqual((original.stat().st_ino, local.stat().st_ino), inodes)
        for path in (original, local):
            self.assertEqual(list(path.parent.iterdir()), [path])
            self.assertEqual(path.read_bytes(), b"data")

    def test_corrupt_store_or_destination_is_not_replaced(self):
        self.dataset.write_bytes(b"data")
        saved = self.storage.store(self.dataset.parent, self.dataset.name)
        original = self.objects / saved["sha256"]
        local = self.downloads / saved["sha256"]
        local.write_bytes(b"else")
        with self.assertRaises(ValueError):
            environments.fetch_artifact(saved["reference"])
        self.assertEqual(local.read_bytes(), b"else")
        local.unlink()
        for data in (b"dat", b"date"):
            with self.subTest(data=data):
                original.write_bytes(data)
                with self.assertRaises(ValueError):
                    self.storage.verify(saved["reference"])
                with self.assertRaises(ValueError):
                    self.storage.store(self.dataset.parent, self.dataset.name)
                with self.assertRaises(RuntimeError):
                    environments.fetch_artifact(saved["reference"])
                self.assertEqual(original.read_bytes(), data)
                self.assertEqual(list(self.objects.iterdir()), [original])
                self.assertEqual(list(self.downloads.iterdir()), [])

    def test_failed_transfers_preserve_valid_downloads(self):
        digest = sha256(b"data").hexdigest()
        path = self.downloads / digest
        reference = worker.ARTIFACT_REFERENCE + digest
        for existing in (False, True):
            if existing:
                path.write_bytes(b"data")
            for data, fault in ((b"dat", None), (b"date", None), (b"da", subprocess.TimeoutExpired("mock", 45)),
                                (b"data", subprocess.CalledProcessError(1, "mock"))):
                def transfer(command, **kwargs):
                    kwargs["stdout"].write(data)
                    if fault:
                        raise fault

                with self.subTest(existing=existing, data=data), patch.object(subprocess, "run", side_effect=transfer):
                    with self.assertRaises(RuntimeError if fault else ValueError):
                        environments.fetch_artifact(reference)
                    self.assertEqual(list(self.downloads.iterdir()), [path] if existing else [])
                    if existing:
                        self.assertEqual(path.read_bytes(), b"data")
