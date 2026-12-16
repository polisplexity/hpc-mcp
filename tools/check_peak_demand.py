"""Compare one synthetic energy job across local execution and simulated Slurm recovery."""

import asyncio
from contextlib import asynccontextmanager
from hashlib import sha256
import json
from pathlib import Path
import shlex
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from hpc_mcp import client, slurm
from tools.check_portable_job import CASE, REPO, check, load, schema, verified_artifact


EXAMPLE = CASE / "peak-demand"
EXPECTED = {"day_kwh": 5437, "peak_kwh": 1116, "start_hour": 17, "window_hours": 3}


def reference(directory):
    # Enumerate every window independently of the program's running total.
    rows = (EXAMPLE / "hourly.csv").read_text(encoding="ascii").splitlines()[1:]
    totals = [sum(map(int, row.split(",")[1:])) for row in rows]
    windows = [sum(totals[i:i + 3]) for i in range(len(totals) - 2)]
    expected = {"day_kwh": sum(totals), "peak_kwh": max(windows),
                "start_hour": windows.index(max(windows)), "window_hours": 3}
    check(expected == EXPECTED, "The independent energy calculation changed")
    output = directory / "native.json"
    subprocess.run([sys.executable, "-I", "-B", "peak.py", "hourly.csv", str(output)],
                   cwd=EXAMPLE, check=True, timeout=15)
    data = output.read_bytes()
    check(json.loads(data) == expected, "Native result differs from the independent calculation")
    return data


def isolated_server(directory, request_id):
    # Only these three test commands are on the server's executable search path.
    commands = directory / "bin"
    commands.mkdir()
    for command in ("sbatch", "squeue", "sacct"):
        shim = commands / command
        args = [sys.executable, "-I", "-B", str(EXAMPLE / "queue_stub.py"), command]
        shim.write_text(f'#!/bin/sh\nexec {shlex.join(args)} "$@"\n', encoding="utf-8")
        shim.chmod(0o700)
    state = directory / "state"
    state.mkdir(mode=0o700)
    (state / "events.jsonl").touch()
    config = StdioServerParameters(
        command=sys.executable, args=["-B", "-m", "hpc_mcp.server"], cwd=REPO,
        env={"PATH": str(commands), "DEMO_REQUEST": request_id, client.JOB_ROOT: str(EXAMPLE),
             slurm.STATE_ROOT: str(state), slurm.PARTITION: "offline", slurm.PYTHON: sys.executable},
    )
    return config, state


@asynccontextmanager
async def connect(config):
    async with stdio_client(config) as (reader, writer):
        async with ClientSession(reader, writer) as session:
            await session.initialize()
            yield session


async def call(session, name, **arguments):
    result = await session.call_tool(name, arguments)
    check(not result.isError, f"Unexpected error from {name}: {result.content}")
    if result.structuredContent is not None:
        return result.structuredContent
    return json.loads(result.content[0].text)


def execution(state):
    rows = [json.loads(line) for line in (state / "events.jsonl").read_bytes().splitlines()]
    events = [row["event"] for row in rows]
    check(events == ["submit", "launch", "exit"],
          "Expected exactly one submission, one runner launch and one exit")
    check(len({row["allocation"] for row in rows}) == 1 and rows[1]["pid"] > 0 and rows[2]["code"] == 0,
          "Simulated allocation did not complete successfully")
    return {"allocation_id": rows[0]["allocation"], "allocations": events.count("submit"),
            "runner_launches": events.count("launch")}


async def compare(directory):
    job = client.prepare(EXAMPLE, "job.json", "local")
    schema("job").validate(job["manifest"])
    digest = client.describe(job)["manifest_sha256"]
    native = reference(directory)
    validator = schema("result")

    def verify(receipt, profile):
        validator.validate(receipt)
        client.verify_receipt(receipt, {**job, "profile": profile})
        check(receipt["status"] == "succeeded", f"{profile} job failed")
        verified_artifact(receipt, native)
        return receipt["artifacts"][0]["sha256"]

    cli = subprocess.run(
        [sys.executable, "-B", "-m", "hpc_mcp.client", "run", "--root", str(EXAMPLE),
         "--manifest", "job.json", "--profile", "local"],
        cwd=REPO, check=True, capture_output=True, timeout=30,
    )
    hashes = {"native": sha256(native).hexdigest(), "cli": verify(json.loads(cli.stdout), "local")}
    request_id = str(uuid4())
    config, state = isolated_server(directory, request_id)
    request = {"manifest": "job.json", "request_id": request_id}
    submissions = []

    async def submit(session):
        response = await call(session, "hpc_slurm_submit", **request)
        submissions.append(response["state"])
        return response

    async with connect(config) as first:
        for profile in ("local", "slurm"):
            prepared = await call(first, "hpc_prepare", manifest="job.json", profile=profile)
            check(prepared == client.describe({**job, "profile": profile}), "MCP prepared a different job")
        direct = await call(first, "hpc_run", manifest="job.json", profile="local")
        hashes["mcp_stdio"] = verify(direct, "local")
        pending = await submit(first)
        check(pending["job_id"] == request_id and pending["state"] == "unknown"
              and pending["native_id"] is None and "receipt" not in pending
              and pending["sources"] == {"squeue": True, "sacct": True},
              "Expected an unacknowledged request with delayed accounting")

    # The first server has exited. The second one must recover from disk and accounting.
    journal = execution(state)
    saved = state / request_id
    check(not (saved / "ack.json").exists(), "The simulated submission unexpectedly returned an ID")
    receipt_before_restart = load(saved / "receipt.json")
    check(load(saved / "intent.json")["manifest_sha256"] == digest, "Stored request identity changed")
    async with connect(config) as second:
        before_accounting = await call(second, "hpc_slurm_status", request_id=request_id)
        check(before_accounting == pending, "A restart alone must not turn an uncertain job into a result")
        (state / "visible").touch()
        recovered = await submit(second)
        observed = await call(second, "hpc_slurm_status", request_id=request_id)
        check(observed == recovered and recovered["state"] == "succeeded", "Recovery was inconsistent")
        check(recovered["sources"]["sacct"] is True and recovered["native_state"] == "COMPLETED"
              and recovered["native_exit_code"] == "0:0", "Missing successful scheduler accounting")
        receipt = recovered["receipt"]
        check(receipt == receipt_before_restart and recovered["job_id"] == receipt["job_id"] == request_id
              and recovered["native_id"] == receipt["native_id"] == journal["allocation_id"],
              "Recovery changed the receipt or allocation")
        hashes["simulated_slurm"] = verify(receipt, "slurm")
        output = await call(second, "hpc_slurm_read_json", request_id=request_id, path="peak.json")
        check(output == {"job_id": request_id, "native_id": journal["allocation_id"], "path": "peak.json",
                         "sha256": hashes["native"], "data": EXPECTED}, "Recovered output differs")
    check(execution(state) == journal, "A retry changed the allocation")
    return {
        "manifest_sha256": digest, "input_sha256": {item["path"]: item["sha256"] for item in job["manifest"]["inputs"]},
        "result": EXPECTED, "result_bytes": len(native), "result_sha256": hashes,
        "local": ["native Python", "CLI", "two MCP stdio sessions", "generated Python runner"],
        "simulated": ["Slurm submission", "lost allocation acknowledgement", "delayed accounting"],
        "recovery": {**journal, "submit_calls": len(submissions), "initial": pending["state"],
                     "after_restart": before_accounting["state"], "accounting": recovered["native_state"],
                     "final": recovered["state"], "original_receipt": receipt == receipt_before_restart},
    }


if __name__ == "__main__":
    with TemporaryDirectory(prefix="hpc-energy-") as temp:
        report = asyncio.run(compare(Path(temp).resolve()))
    print(json.dumps(report, sort_keys=True, indent=2))
