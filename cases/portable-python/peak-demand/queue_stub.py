"""Private command doubles for the offline example. No scheduler is contacted."""

import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
from uuid import UUID


def main():
    operation, *args = sys.argv[1:]
    state = Path(os.environ["POLISPLEXITY_HPC_SLURM_STATE"])
    request = UUID(os.environ["DEMO_REQUEST"])
    directory = state / str(request)
    name = f"polishpc-{request.hex}"
    journal = state / "events.jsonl"
    events = [json.loads(line) for line in journal.read_bytes().splitlines()]

    def record(event, **fields):
        with journal.open("a", encoding="utf-8") as stream:
            print(json.dumps({"event": event, **fields}), file=stream)

    if operation == "sbatch":
        # Count every attempt. This double must never deduplicate for the client.
        allocation = str(701 + sum(row["event"] == "submit" for row in events))
        record("submit", allocation=allocation)
        if (f"--job-name={name}" not in args or f"--chdir={directory}" not in args
                or not (directory / "intent.json").is_file()):
            raise ValueError("Unexpected simulated allocation")
        command = [sys.executable, "-I", "-B", "runner.py"]
        if sys.stdin.buffer.read().splitlines()[-1] != ("exec " + shlex.join(command)).encode():
            raise ValueError("Unexpected runner command")
        with subprocess.Popen(command, cwd=directory, env={"SLURM_JOB_ID": allocation},
                              stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL) as process:
            record("launch", allocation=allocation, pid=process.pid)
            try:
                code = process.wait(timeout=12)
            except subprocess.TimeoutExpired:
                process.kill()
                raise
        record("exit", allocation=allocation, code=code)
        # Withhold the allocation ID from the caller even though the runner finished.
        return

    if operation not in ("squeue", "sacct") or f"--name={name}" not in args or f"--user={os.getuid()}" not in args:
        raise ValueError("Unexpected simulated queue query")
    if operation == "sacct" and (state / "visible").is_file():
        for row in events:
            if row["event"] == "exit":
                status = "COMPLETED" if row["code"] == 0 else "FAILED"
                print(f"{row['allocation']}|{name}|{status}|{row['code']}:0|synthetic|synthetic|synthetic|1")


if __name__ == "__main__":
    main()
