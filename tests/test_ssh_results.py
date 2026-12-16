"""Use a fake transport for every recovery check."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from hpc_mcp import client, environments, worker


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.job = client.prepare(Path(__file__).resolve().parents[1], "cases/portable-python/job.json", "local")
        self.job["profile"] = "ssh-r"
        self.job_id = "00000000-0000-4000-8000-000000000001"
        self.env_id = "c" * 64
        now = worker.timestamp()
        with TemporaryDirectory() as tmp:
            (Path(tmp) / "result.json").write_bytes(b"{}")
            receipt = worker.job_receipt(Path(tmp), self.job["manifest"], "ssh-r", self.job_id,
                                         "a"*64, "4.5.1", now, now, 0, False)
        self.envelope = dict(job_id=self.job_id, native_id=receipt["native_id"], state="succeeded",
                             manifest_sha256=receipt["manifest_sha256"], environment_id=self.env_id,
                             native_exit_code=0, receipt=receipt)

    def calls(self, envelope, reject):
        with patch.object(environments, "request", return_value=envelope) as transport, \
                patch.object(environments, "environment_lock", return_value={"r_version": "4.5.1"}), \
                patch.object(client, "prepare", return_value=self.job):
            for operation in ("status", "submit"):
                with self.subTest(operation=operation):
                    def run():
                        if operation == "status":
                            return environments.ssh_status(self.job_id)
                        return environments.ssh_submit(Path("."), "test", "job.json", self.job_id, self.env_id)
                    if reject:
                        with self.assertRaises(RuntimeError):
                            run()
                    else:
                        self.assertEqual(run(), envelope)
            self.assertEqual(transport.call_count, 2)

    def test_contradictory_receipts(self):
        for field, value in [("job_id", "00000000-0000-4000-8000-000000000002"),
                             ("native_id", "b"*64), ("manifest_sha256", "0"*64),
                             ("status", "failed"), ("exit_code", 7), ("profile", "local")]:
            with self.subTest(field=field):
                result = deepcopy(self.envelope)
                result["receipt"][field] = value
                self.calls(result, True)
        self.calls(dict(self.envelope, native_exit_code=7), True)
        self.calls(dict(self.envelope, state="active"), True)

    def test_pending_and_completed(self):
        self.calls(self.envelope, False)
        pending = {k: v for k, v in self.envelope.items() if k not in ("receipt", "native_exit_code")}
        self.calls(pending, True)
        for state in ("unknown", "submitted", "active"):
            self.calls(dict(pending, state=state), False)
        self.calls(dict(pending, state="unknown", native_id=None), False)
