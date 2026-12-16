"""Offline consistency checks against the portable worker's own receipts."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from hpc_mcp import client, worker


class ReceiptTests(unittest.TestCase):
    def setUp(self):
        self.package = client.prepare(Path(__file__).resolve().parents[1], "cases/portable-python/job.json", "local")

    def receipt(self, code=0, timed_out=False, output=True):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            if output:
                (root / "result.json").write_bytes(b"{}")
            now = worker.timestamp()
            return worker.job_receipt(root, self.package["manifest"], "local",
                                      "00000000-0000-4000-8000-000000000001", "1", "3.11.0",
                                      now, now, code, timed_out)

    def test_false_success(self):
        for status, receipt in (
            ("missing_outputs", self.receipt(output=False)),
            ("failed", self.receipt(code=7, output=False)),
            ("timed_out", self.receipt(code=-9, timed_out=True, output=False)),
            ("succeeded", self.receipt()),
        ):
            with self.subTest(original=status):
                self.assertEqual(receipt["status"], status)
                client.verify_receipt(receipt, self.package)
                if status == "succeeded":
                    receipt["exit_code"] = 7
                else:
                    receipt["status"] = "succeeded"
                with self.assertRaises(RuntimeError):
                    client.verify_receipt(receipt, self.package)

    def test_digest_still_required(self):
        receipt = self.receipt()
        receipt["artifacts"][0]["sha256"] = "0" * 64
        with self.assertRaisesRegex(RuntimeError, "digest"):
            client.verify_receipt(receipt, self.package)

    def test_invalid_outcomes(self):
        for changes in (dict(exit_code=False), dict(status="missing_outputs"), dict(status="failed"),
                        dict(status="unknown"), dict(unavailable_outputs="")):
            with self.subTest(changes=changes), self.assertRaises(RuntimeError):
                client.verify_receipt({**self.receipt(), **changes}, self.package)
