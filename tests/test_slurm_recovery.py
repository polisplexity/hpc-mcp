"""Reconcile real local job files with a simulated single-node Slurm queue."""

from copy import deepcopy
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import UUID

from hpc_mcp import client, slurm, worker


class SlurmRecoveryTests(unittest.TestCase):
    request = "00000000-0000-4000-8000-000000000005"
    native_id = "57"
    name = f"polishpc-{UUID(request).hex}"

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.directory = self.root / self.request
        self.package = client.prepare(Path(__file__).resolve().parents[1], "cases/portable-python/job.json", "slurm")
        self.queue = []
        self.accounting = []
        self.submissions = 0
        self.drop_reply = False
        transport = patch.object(slurm, "native", side_effect=self.native)
        self.transport = transport.start()
        self.addCleanup(transport.stop)

    def profile(self):
        return slurm.SlurmProfile(self.root, "local-test")

    def native(self, command, *, data=None):
        if command[0] == "sbatch":
            self.submissions += 1
            self.assertIn(f"--job-name={self.name}", command)
            self.assertTrue((self.directory / "intent.json").is_file())
            if self.drop_reply:
                raise subprocess.TimeoutExpired(command, 15)
            output = self.native_id + "\n"
        else:
            self.assertIn(command[0], ("squeue", "sacct"))
            self.assertIn(f"--name={self.name}", command)
            rows = self.queue if command[0] == "squeue" else self.accounting
            if rows is None:
                raise OSError("Simulated scheduler outage")
            output = "".join("|".join(row) + "\n" for row in rows)
        return subprocess.CompletedProcess(command, 0, stdout=output.encode())

    def submit(self):
        return self.profile().submit(self.package, self.request)

    def status(self):
        return self.profile().status(self.request)

    def row(self, state="COMPLETED", code="0:0", native_id=None, name=None):
        return [native_id or self.native_id, name or self.name, state, code, "start", "start", "end", "1"]

    def save_receipt(self, package=None, code=0, output=True):
        package = package or self.package
        with TemporaryDirectory() as tmp:
            work = Path(tmp)
            if output:
                (work / "result.json").write_bytes(b"{}")
            now = worker.timestamp()
            receipt = worker.job_receipt(work, package["manifest"], package["profile"], self.request,
                                         self.native_id, "3.10.12", now, now, code, False)
        worker.atomic_json(self.directory / "receipt.json", receipt)
        return receipt

    def run_local_runner(self):
        return subprocess.run(
            [sys.executable, "-I", "-B", "runner.py"], cwd=self.directory, capture_output=True,
            env={"SLURM_JOB_ID": self.native_id}, text=True, timeout=20,
        )

    def assert_unknown(self, result):
        self.assertEqual(result["state"], "unknown")
        self.assertNotIn("receipt", result)

    def test_lost_reply_and_late_accounting(self):
        self.drop_reply = True
        self.queue = [[self.native_id, self.name, "RUNNING"]]
        self.assertEqual(self.submit()["state"], "active")
        self.assertFalse((self.directory / "ack.json").exists())
        run = self.run_local_runner()
        self.assertEqual(run.returncode, 0, run.stderr)
        self.queue = []
        self.assert_unknown(self.submit())
        self.accounting = [self.row(name=self.name + "-other")]
        self.assert_unknown(self.status())
        self.accounting.append(self.row())
        result = self.status()
        self.assertEqual(result["state"], "succeeded")
        self.assertEqual(result["native_id"], self.native_id)
        self.assertEqual(result["receipt"]["manifest_sha256"], client.describe(self.package)["manifest_sha256"])
        self.assertEqual(self.submit(), result)
        self.assertEqual(self.profile().cancel(self.request), result)
        self.assertEqual(self.profile().cancel(self.request), result)
        self.assertEqual(self.submissions, 1)

    def test_matching_replacements_cannot_override_intent(self):
        self.submit()
        self.accounting = [self.row()]
        for field in ("manifest", "profile", "files"):
            with self.subTest(field=field):
                changed = deepcopy(self.package)
                if field == "manifest":
                    changed["manifest"]["argv"].extend(["--mode", "compute"])
                elif field == "profile":
                    changed["profile"] = "local"
                else:
                    changed["files"]["parameters.json"] = "e30="
                worker.atomic_json(self.directory / "package.json", changed)
                receipt = self.save_receipt(changed)
                client.verify_receipt(receipt, changed)
                for operation in (self.status, self.submit):
                    with self.assertRaisesRegex(ValueError, "manifest|profile|digest"):
                        operation()
        self.assertEqual(self.submissions, 1)

    def test_runner_refuses_changed_manifest_before_execution(self):
        self.submit()
        changed = deepcopy(self.package)
        changed["manifest"]["argv"].extend(["--mode", "compute"])
        worker.atomic_json(self.directory / "package.json", changed)
        run = self.run_local_runner()
        self.assertNotEqual(run.returncode, 0)
        self.assertIn("manifest", run.stderr)
        self.assertFalse((self.directory / "receipt.json").exists())

    def test_conflicting_observations_stay_unknown(self):
        self.submit()
        self.save_receipt()
        for records in (
            [self.row(native_id="58")],
            [self.row(), self.row(native_id="58")],
            [self.row("FAILED", "7:0"), self.row()],
            [self.row(), self.row("CANCELLED", "0:15")],
            [self.row("FAILED", "0:0")],
            [self.row("COMPLETED", "7:0")],
        ):
            with self.subTest(records=records):
                self.accounting = records
                self.assert_unknown(self.status())

    def test_ambiguous_queue_stays_unknown(self):
        self.submit()
        self.queue = [[self.native_id, self.name, "RUNNING"], [self.native_id, self.name, "COMPLETING"]]
        self.assert_unknown(self.status())

    def test_terminal_accounting_while_still_in_queue(self):
        self.submit()
        self.save_receipt()
        for row, expected in ((self.row(), "succeeded"), (self.row("CANCELLED by 1000", "0:15"), "cancelled")):
            with self.subTest(expected=expected):
                self.queue = [[self.native_id, self.name, "RUNNING"]]
                self.accounting = [row]
                self.assert_unknown(self.status())
                self.queue = []
                self.assertEqual(self.status()["state"], expected)

    def test_invalid_ack_is_not_a_lost_reply(self):
        self.submit()
        self.save_receipt()
        self.accounting = [self.row()]
        worker.atomic_json(self.directory / "ack.json", {"native_id": None})
        self.assert_unknown(self.status())

    def test_unacknowledged_non_numeric_allocation_is_not_a_job(self):
        self.drop_reply = True
        self.assert_unknown(self.submit())
        receipt = self.save_receipt()
        self.accounting = [self.row(native_id="57.batch")]
        worker.atomic_json(self.directory / "receipt.json", {**receipt, "native_id": "57.batch"})
        self.assert_unknown(self.status())

    def test_missing_package_with_completed_job_stays_unknown(self):
        self.submit()
        self.save_receipt()
        self.accounting = [self.row()]
        (self.directory / "package.json").unlink()
        self.assert_unknown(self.status())

    def test_receipt_identity_and_exit_must_match_accounting(self):
        self.submit()
        self.accounting = [self.row()]
        receipt = self.save_receipt()
        for key, value in (("native_id", "58"), ("job_id", "00000000-0000-4000-8000-000000000006")):
            with self.subTest(key=key):
                worker.atomic_json(self.directory / "receipt.json", {**receipt, key: value})
                self.assert_unknown(self.status())
        self.save_receipt(code=7, output=False)
        self.assert_unknown(self.status())
        self.accounting = [self.row("COMPLETED", "7:0")]
        self.assert_unknown(self.status())
        self.accounting = [self.row("FAILED", "7:0")]
        self.assertEqual(self.status()["state"], "failed")
        self.save_receipt(output=False)
        self.accounting = [self.row()]
        self.assertEqual(self.status()["state"], "missing_outputs")

    def test_absent_evidence_and_scheduler_outage(self):
        self.drop_reply = True
        self.assert_unknown(self.submit())
        self.accounting = [self.row()]
        self.assert_unknown(self.status())
        self.save_receipt()
        self.accounting = self.queue = None
        result = self.submit()
        self.assert_unknown(result)
        self.assertEqual(result["sources"], {"squeue": False, "sacct": False})
        self.assertEqual(self.submissions, 1)

    def test_cancelled_without_receipt(self):
        self.submit()
        self.accounting = [self.row("CANCELLED by 1000", "0:15")]
        result = self.status()
        self.assertEqual(result["state"], "cancelled")
        self.assertEqual(result["native_state"], "CANCELLED")
        self.assertNotIn("receipt", result)

    def test_unregistered_request_never_contacts_scheduler(self):
        with self.assertRaisesRegex(ValueError, "Unknown Slurm request"):
            self.status()
        with self.assertRaisesRegex(ValueError, "Unknown Slurm request"):
            self.profile().cancel(self.request)
        self.transport.assert_not_called()
