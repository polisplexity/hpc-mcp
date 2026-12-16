"""Regression checks for the Linux offline acceptance command."""

from contextlib import redirect_stderr
from io import StringIO
import unittest
from unittest.mock import patch

from tools import check_offline


class OfflineTests(unittest.TestCase):
    def test_missing_tests_fail_even_when_discovery_succeeds(self):
        with patch.object(unittest.TestLoader, "discover", return_value=unittest.TestSuite()):
            with redirect_stderr(StringIO()), self.assertRaisesRegex(RuntimeError, "Required tests"):
                check_offline.check_tests()

    def test_recorded_ssh_cases_are_replay_only(self):
        cases = set()
        for scope, name, args in check_offline.commands():
            if args[0] == "-m" and args[1].startswith("tools.run_hermes_"):
                self.assertEqual(scope, "replay")
                self.assertEqual(args[:-1], ["-m", f"tools.run_hermes_{name}", "--verify-only", "--output"])
                self.assertTrue((args[-1] / "record.json").is_file())
                cases.add(name)
        self.assertEqual(cases, {"environment", "r", "r_storage", "r_download", "ssh_recovery"})

    def test_empty_trace_requires_the_specific_rejection(self):
        with patch.object(check_offline.subprocess, "run") as run:
            run.return_value.returncode = 1
            run.return_value.stderr = check_offline.EMPTY_TRACE_ERROR + "\n"
            check_offline.run_check("negative", [])
            for code, error in ((0, ""), (1, "ImportError"), (2, check_offline.EMPTY_TRACE_ERROR)):
                with self.subTest(code=code), self.assertRaises(RuntimeError):
                    run.return_value.returncode = code
                    run.return_value.stderr = error
                    check_offline.run_check("negative", [])
