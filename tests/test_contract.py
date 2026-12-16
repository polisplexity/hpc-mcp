"""Cross-check v1 schemas, Linux profile limits and archived worker receipts."""

import asyncio
from copy import deepcopy
from itertools import product
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from hpc_mcp import client, server, worker
from tools.check_portable_job import check_tools, schema


ROOT = Path(__file__).resolve().parents[1]
LIMITS = {
    "local": (4, 512, 30),
    "ssh": (1, 128, 15),
    "ssh-env": (1, 1024, 15),
    "ssh-r": (1, 1024, 15),
    "slurm": (4, 512, 30),
}
FIELDS = ("cpus", "memory_mib", "wall_time_seconds")
MINIMUM = (1, 64, 1)


def manifest(runtime, resources):
    entry = "sample.R" if runtime == "rscript" else "sample.py"
    return {
        "version": worker.JOB_VERSION, "runtime": runtime, "entrypoint": entry, "argv": [],
        "inputs": [{"path": entry, "sha256": worker.digest(b"")}],
        "outputs": ["output.txt"], "resources": dict(zip(FIELDS, resources)),
    }


def receipt(job, profile, code=0, timeout=False, output=True):
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        if output:
            (root / "output.txt").write_bytes(b"ok")
        now = worker.timestamp()
        return worker.job_receipt(root, job, profile, "00000000-0000-4000-8000-000000000008",
                                  "1", "4.5.2" if profile == "ssh-r" else "3.10.12",
                                  now, now, code, timeout)


def archived_receipts(node):
    if isinstance(node, dict):
        if node.get("version") == worker.RESULT_VERSION:
            yield node
        else:
            for value in node.values():
                yield from archived_receipts(value)
    elif isinstance(node, list):
        for value in node:
            yield from archived_receipts(value)


class ContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.job = schema("job")
        cls.result = schema("result")

    def test_profile_boundaries(self):
        self.assertEqual(worker.PROFILES, LIMITS)
        for profile, maxima in LIMITS.items():
            runtime = "rscript" if profile == "ssh-r" else "python3"
            for values in (MINIMUM, maxima):
                job = manifest(runtime, values)
                worker.validate_manifest(job, profile)
                self.job.validate(job)
                result = receipt(job, profile)
                self.result.validate(result)
                client.verify_receipt(result, {"profile": profile, "manifest": job})
            for field, lower, upper in zip(FIELDS, MINIMUM, maxima):
                for value in (lower - 1, upper + 1):
                    with self.subTest(profile=profile, field=field, value=value):
                        invalid = {**job, "resources": {**job["resources"], field: value}}
                        with self.assertRaisesRegex(ValueError, field):
                            worker.validate_manifest(invalid, profile)
                        self.assertFalse(self.result.is_valid({**result, "resources": invalid["resources"]}))

    def test_advertised_tool_arguments(self):
        tools = asyncio.run(server.server.list_tools())
        check_tools(tools)
        with self.assertRaisesRegex(ValueError, "Unexpected MCP tools"):
            check_tools(tools[:-1])
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            check_tools([*tools, tools[0]])
        for name, profile in (("hpc_run", "slurm"), ("hpc_prepare", "unknown")):
            changed = deepcopy(tools)
            inputs = next(tool.inputSchema for tool in changed if tool.name == name)
            inputs["properties"]["profile"]["enum"].append(profile)
            with self.assertRaisesRegex(ValueError, name):
                check_tools(changed)
        changed = deepcopy(tools)
        inputs = next(tool.inputSchema for tool in changed if tool.name == "hpc_ssh_submit")
        inputs["required"].remove("expected_environment_id")
        with self.assertRaisesRegex(ValueError, "hpc_ssh_submit"):
            check_tools(changed)

    def test_job_accepts_only_feasible_resource_combinations(self):
        # A job has no profile field. At least one compatible profile must be able to run it.
        for runtime, cpus, memory, seconds in product(
            ("python3", "rscript"), (1, 2, 4, 5), (128, 512, 513, 1024, 1025), (15, 16, 30, 31),
        ):
            values = (cpus, memory, seconds)
            job = manifest(runtime, values)
            compatible = any(
                (profile == "ssh-r") == (runtime == "rscript")
                and all(value <= limit for value, limit in zip(values, maxima))
                for profile, maxima in LIMITS.items()
            )
            self.assertEqual(self.job.is_valid(job), compatible, (runtime, values))

    def test_profile_specific_references(self):
        for profile in LIMITS:
            runtime = "rscript" if profile == "ssh-r" else "python3"
            wrong = manifest("python3" if runtime == "rscript" else "rscript", MINIMUM)
            with self.assertRaises(ValueError):
                worker.validate_manifest(wrong, profile)
            job = manifest(runtime, MINIMUM)
            data = {"path": "sample.dat", "sha256": "a" * 64, "source": "sample.dat", "size_bytes": 1}
            for variant in ({**job, "output_mode": "reference"}, {**job, "inputs": [*job["inputs"], data]}):
                with self.subTest(profile=profile, output="output_mode" in variant):
                    self.assertEqual(self.job.is_valid(variant), profile == "ssh-r")
                    if profile == "ssh-r":
                        worker.validate_manifest(variant, profile)
                    else:
                        with self.assertRaises(ValueError):
                            worker.validate_manifest(variant, profile)
        self.assertEqual(self.job.schema["properties"]["inputs"]["maxItems"], worker.MAX_FILES)
        self.assertEqual(self.job.schema["properties"]["outputs"]["maxItems"], worker.MAX_FILES)
        self.assertEqual(self.job.schema["properties"]["inputs"]["items"]["properties"]["size_bytes"]["maximum"],
                         worker.MAX_REMOTE_INPUT_BYTES)
        defs = self.result.schema["$defs"]
        self.assertEqual(defs["artifact"]["properties"]["size_bytes"]["maximum"], worker.MAX_FILE_BYTES)
        self.assertEqual(defs["reference"]["properties"]["size_bytes"]["maximum"], worker.MAX_REFERENCED_OUTPUT_BYTES)

    def test_receipt_diagnostics_and_scheduler_states(self):
        job = manifest("python3", MINIMUM)
        package = {"profile": "local", "manifest": job}
        for expected, code, timed_out, output in (
            ("succeeded", 0, False, True), ("missing_outputs", 0, False, False),
            ("failed", 7, False, False), ("failed", 7, False, True),
            ("timed_out", -9, True, False), ("timed_out", 0, True, True),
        ):
            result = receipt(job, "local", code, timed_out, output)
            self.assertEqual(result["status"], expected)
            self.result.validate(result)
            client.verify_receipt(result, package)
            for status in ("succeeded", "failed", "missing_outputs", "cancelled", "unknown", "submitted", "active"):
                # A receipt alone cannot establish that the worker's timeout fired.
                if status == expected or timed_out:
                    continue
                with self.subTest(original=expected, status=status, output=output):
                    changed = {**result, "status": status}
                    with self.assertRaises(RuntimeError):
                        client.verify_receipt(changed, package)
                    self.assertFalse(self.result.is_valid(changed))
        empty = {**receipt(job, "local"), "artifacts": []}
        self.assertFalse(self.result.is_valid(empty))
        with self.assertRaises(RuntimeError):
            client.verify_receipt(empty, package)

    def test_archived_v1_receipts(self):
        profiles = set()
        count = 0
        for path in sorted((ROOT / "cases").glob("*/evidence/**/*.json*")):
            if path.suffix not in (".json", ".jsonl"):
                continue
            raw = path.read_bytes()
            for record in raw.splitlines() if path.suffix == ".jsonl" else [raw]:
                if not record.strip():
                    continue
                for result in archived_receipts(json.loads(record)):
                    with self.subTest(path=path.relative_to(ROOT), job=result.get("job_id")):
                        self.result.validate(result)
                        client.verify_outcome(result)
                        profiles.add(result["profile"])
                        count += 1
        self.assertEqual(profiles, set(LIMITS))
        self.assertGreaterEqual(count, 35)
