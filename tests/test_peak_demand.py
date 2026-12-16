"""Exercise the recovery example's failure checks without a cluster."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from hpc_mcp import client
from tools import check_offline
from tools.check_peak_demand import EXAMPLE, execution


class PeakDemandTests(unittest.TestCase):
    def test_altered_input_rejected_before_execution(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            for name in ("job.json", "peak.py", "hourly.csv"):
                (root / name).write_bytes((EXAMPLE / name).read_bytes())
            client.prepare(root, "job.json", "local")
            data = root / "hourly.csv"
            data.write_bytes(data.read_bytes().replace(b"141,135", b"142,135", 1))
            for profile in ("local", "slurm"):
                with self.subTest(profile=profile), self.assertRaisesRegex(ValueError, "Input hash mismatch"):
                    client.prepare(root, "job.json", profile)

    def test_duplicate_or_incomplete_launch_is_rejected(self):
        submit = {"event": "submit", "allocation": "701"}
        launch = {"event": "launch", "allocation": "701", "pid": 123}
        exit_record = {"event": "exit", "allocation": "701", "code": 0}
        complete = [submit, launch, exit_record]
        with TemporaryDirectory() as temp:
            root = Path(temp)
            for rows in (complete + [submit], complete * 2, [submit, launch], [submit, launch, launch, exit_record],
                         [submit, launch, {**exit_record, "code": 7}],
                         [submit, launch, {**exit_record, "allocation": "702"}]):
                with self.subTest(events=rows), self.assertRaises(ValueError):
                    (root / "events.jsonl").write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
                    execution(root)

    def test_offline_suite_includes_recovery(self):
        checks = [entry for entry in check_offline.commands() if entry[1] == "peak_demand"]
        self.assertEqual(checks, [("simulated_slurm", "peak_demand", ["-m", "tools.check_peak_demand"])])
