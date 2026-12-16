"""Exercise Linux file locking and recovery with a simulated Slurm controller."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import fcntl
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest
from unittest.mock import patch
from uuid import UUID

from hpc_mcp import client, slurm, worker


def interrupt_write(filename, *, after=False):
    def write(path, value):
        if path.name != filename or after:
            worker.atomic_json(path, value)
        if path.name == filename:
            raise InterruptedError(filename)

    return patch.object(slurm, "atomic_json", side_effect=write)


class SlurmLifecycleTests(unittest.TestCase):
    request = "00000000-0000-4000-8000-000000000006"
    other = "00000000-0000-4000-8000-000000000016"
    name = f"polishpc-{UUID(request).hex}"

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.directory = self.root / self.request
        self.package = client.prepare(Path(__file__).resolve().parents[1], "cases/portable-python/job.json", "slurm")
        self.submitted = []
        self.cancelled = []
        self.allocations = {}
        self.guard_override = None
        self.cancel_error = None
        transport = patch.object(slurm, "native", side_effect=self.native)
        transport.start()
        self.addCleanup(transport.stop)

    def profile(self):
        return slurm.SlurmProfile(self.root, "local-test")

    def submit(self):
        return self.profile().submit(self.package, self.request)

    def cancel(self):
        return self.profile().cancel(self.request)

    def native(self, command, *, data=None):
        op = command[0]
        self.assertIn(op, ("sbatch", "squeue", "sacct", "scancel"))
        option = "--job-name=" if op == "sbatch" else "--name="
        name, = [arg[len(option):] for arg in command if arg.startswith(option)]
        if op != "sbatch":
            self.assertIn(f"--user={os.getuid()}", command)
        if op == "sbatch":
            self.submitted.append(name)
            native_id = str(100 + len(self.submitted))
            self.allocations[name] = (native_id, "RUNNING")
            output = native_id
        elif name not in self.allocations:
            self.assertNotEqual(op, "scancel")
            output = ""
        else:
            native_id, state = self.allocations[name]
            output = ""
            if op == "scancel":
                self.assertIn("--partition=local-test", command)
                self.assertEqual(command[-1], native_id)
                if self.cancel_error == "missing":
                    raise FileNotFoundError("scancel")
                self.cancelled.append((name, native_id))
                if self.cancel_error == "timeout":
                    raise subprocess.TimeoutExpired(command, 15)
                if self.cancel_error == "nonzero":
                    return subprocess.CompletedProcess(command, 1, stdout=b"")
            elif op == "sacct":
                if state == "CANCELLED":
                    output = f"{native_id}|{name}|CANCELLED by 1000|0:15|start|start|end|1"
            elif "--format=%i|%j" in command:
                self.assertIn("--partition=local-test", command)
                output = self.guard_override if self.guard_override is not None else f"{native_id}|{name}"
            elif state != "CANCELLED":
                output = f"{native_id}|{name}|{state}"
        return subprocess.CompletedProcess(command, 0, stdout=output.encode())

    def together(self, operation):
        # Both clients must open the lock before either can acquire it.
        barrier = Barrier(2, timeout=10)
        acquire = fcntl.flock

        def synchronized(stream, mode):
            barrier.wait()
            return acquire(stream, mode)

        with patch.object(fcntl, "flock", synchronized), ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(operation) for _ in range(2)]
            return [future.result(timeout=20) for future in futures]

    def test_concurrent_submit_and_conflict(self):
        results = self.together(self.submit)
        self.assertCountEqual([r["state"] for r in results], ["submitted", "active"])
        self.assertEqual({r["native_id"] for r in results}, {"101"})
        second = self.profile().submit(self.package, self.other)
        self.assertEqual(second["native_id"], "102")
        changed = deepcopy(self.package)
        changed["manifest"]["argv"].append("--changed")
        with self.assertRaisesRegex(ValueError, "different manifest"):
            self.profile().submit(changed, self.request)
        self.assertEqual(slurm.read_json(self.directory / "package.json"), self.package)
        self.assertEqual(self.submit()["native_id"], "101")
        self.assertEqual(self.submitted, [self.name, f"polishpc-{UUID(self.other).hex}"])

    def test_before_submit_intent_allows_retry(self):
        with interrupt_write("intent.json"), self.assertRaises(InterruptedError):
            self.submit()
        self.assertEqual(self.submit()["state"], "submitted")
        self.assertEqual(self.submitted, [self.name])

    def test_after_submit_intent_stays_unknown(self):
        with interrupt_write("intent.json", after=True), self.assertRaises(InterruptedError):
            self.submit()
        self.assertEqual(self.submit()["state"], "unknown")
        self.assertEqual(self.cancel()["state"], "unknown")
        self.assertEqual(self.submitted, [])
        self.assertEqual(self.cancelled, [])

    def test_lost_submit_ack_recovers_by_name(self):
        with interrupt_write("ack.json"), self.assertRaises(InterruptedError):
            self.submit()
        recovered = self.submit()
        self.assertEqual((recovered["state"], recovered["native_id"]), ("active", "101"))
        self.assertEqual(self.submitted, [self.name])

    def check_cancel_recovery(self):
        self.assertEqual(self.cancel()["state"], "active")
        self.allocations[self.name] = ("101", "CANCELLED")
        result = self.cancel()
        self.assertEqual(result["state"], "cancelled")
        self.assertEqual(self.cancel(), result)
        self.assertEqual(self.submit(), result)
        self.assertEqual(self.cancelled, [(self.name, "101")])

    def test_concurrent_cancel_leaves_other_job_running(self):
        self.submit()
        self.profile().submit(self.package, self.other)
        for result in self.together(self.cancel):
            self.assertEqual(result["state"], "active")
        self.assertEqual(self.cancelled, [(self.name, "101")])
        self.check_cancel_recovery()
        other = self.profile().status(self.other)
        self.assertEqual((other["native_id"], other["native_state"]), ("102", "RUNNING"))

    def test_lost_cancel_response(self):
        self.submit()
        self.cancel_error = "timeout"
        self.assertEqual(self.cancel()["state"], "active")
        self.assertEqual(self.cancelled, [(self.name, "101")])
        self.cancel_error = None
        self.assertFalse((self.directory / "cancel-ack.json").exists())
        self.check_cancel_recovery()

    def test_lost_cancel_ack(self):
        self.submit()
        with interrupt_write("cancel-ack.json"), self.assertRaises(InterruptedError):
            self.cancel()
        self.assertEqual(self.cancelled, [(self.name, "101")])
        self.check_cancel_recovery()

    def test_interruption_before_cancel_intent_allows_retry(self):
        self.submit()
        with interrupt_write("cancel-intent.json"), self.assertRaises(InterruptedError):
            self.cancel()
        self.assertEqual(self.cancelled, [])
        self.check_cancel_recovery()

    def test_interruption_after_cancel_intent_only_polls(self):
        self.submit()
        with interrupt_write("cancel-intent.json", after=True), self.assertRaises(InterruptedError):
            self.cancel()
        self.assertFalse((self.directory / "cancel-ack.json").exists())
        self.assertEqual(self.cancel()["state"], "active")
        self.assertEqual(self.cancelled, [])

    def test_unconfirmed_cancel_never_switches_allocations(self):
        with interrupt_write("ack.json"), self.assertRaises(InterruptedError):
            self.submit()
        self.cancel_error = "timeout"
        self.assertEqual(self.cancel()["state"], "active")
        self.allocations[self.name] = ("102", "RUNNING")
        self.assertEqual(self.cancel()["state"], "unknown")
        self.assertEqual(self.cancelled, [(self.name, "101")])

    def test_nonzero_cancel_does_not_confirm_or_repeat_dispatch(self):
        self.submit()
        self.cancel_error = "nonzero"
        with self.assertRaisesRegex(RuntimeError, "did not acknowledge"):
            self.cancel()
        self.assertFalse((self.directory / "cancel-ack.json").exists())
        self.assertEqual(self.cancelled, [(self.name, "101")])
        self.cancel_error = None
        self.check_cancel_recovery()

    def test_cancel_never_started(self):
        self.submit()
        self.cancel_error = "missing"
        with self.assertRaisesRegex(RuntimeError, "unavailable"):
            self.cancel()
        self.assertEqual(self.cancelled, [])
        self.cancel_error = None
        self.check_cancel_recovery()

    def test_conflicting_cancel_ack_stays_unknown(self):
        self.submit()
        worker.atomic_json(self.directory / "cancel-ack.json", {"native_id": "102"})
        self.assertEqual(self.cancel()["state"], "unknown")
        (self.directory / "cancel-ack.json").write_bytes(b"{")
        self.assertEqual(self.cancel()["state"], "unknown")
        self.assertEqual(self.cancelled, [])

    def test_cancel_requires_exact_live_match(self):
        self.submit()
        for row in ("", f"102|{self.name}", f"101|{self.name}-other", f"101|{self.name}\n102|{self.name}"):
            with self.subTest(row=row):
                self.guard_override = row
                self.assertEqual(self.cancel()["state"], "active")
                self.assertEqual(self.cancelled, [])
        self.guard_override = None
        self.allocations[self.name] = ("101", "COMPLETING")
        self.assertEqual(self.cancel()["native_state"], "COMPLETING")
        self.assertEqual(self.cancelled, [])
