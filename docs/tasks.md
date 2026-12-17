# Contribute to HPC MCP

Can you verify the exact file a computation produced? Start by comparing a
native Python run with a local HPC MCP receipt. A receipt records the job,
its exit status and the files it returned. You can do this exercise offline
with Python alone. See the [road to 1.0](road-to-1.0.md) for current work
and the [RC1 roadmap](roadmap.md) for the earlier acceptance steps.

For a reproducible baseline, use the [v0.1.0-rc.1 release](https://github.com/polisplexity/hpc-mcp/releases/tag/v0.1.0-rc.1).
The [master test record](../MASTER_TEST_RECORD.md) distinguishes the December
candidate from earlier pilots. Report the revision you actually tested.

## First task · Compare a local result byte for byte

Use a clean checkout on Linux with Python 3.10 or later. Record the Git
revision with `git rev-parse HEAD` or the SHA-256 of the downloaded
source ZIP. From the source root, review the
[program](../cases/portable-python/program.py) and
[manifest](../cases/portable-python/job.json). Run only trusted code.
This example counts prime numbers in a set of intervals. It requests one
CPU, 128 MiB and ten seconds. Run the block in a fresh shell. It writes
three files in a new temporary directory and stops at the first error.

```sh
set -eu
python3 --version
case_dir=cases/portable-python
out=$(mktemp -d)
echo "Local results in $out"
python3 -I -B "$case_dir/program.py" "$case_dir/parameters.json" "$out/native.json"
python3 -B -m hpc_mcp.client prepare --root "$case_dir" --manifest job.json > "$out/prepare.json"
python3 -B -m hpc_mcp.client run --root "$case_dir" --manifest job.json > "$out/receipt.json"
python3 -I -B - "$out" <<'PY'
import base64, hashlib, json, sys
from pathlib import Path
root = Path(sys.argv[1])
expected = (root / "native.json").read_bytes()
prepared = json.loads((root / "prepare.json").read_bytes())
receipt = json.loads((root / "receipt.json").read_bytes())
artifact, = receipt["artifacts"]
actual = base64.b64decode(artifact["base64"], validate=True)
digest = hashlib.sha256(actual).hexdigest()
if not (prepared["profile"] == receipt["profile"] == "local"
        and prepared["manifest_sha256"] == receipt["manifest_sha256"]
        and receipt["status"] == "succeeded" and receipt["exit_code"] == 0
        and artifact["path"] == "result.json" and actual == expected
        and artifact["size_bytes"] == len(actual) and artifact["sha256"] == digest):
    raise SystemExit("Receipt or output mismatch")
print(len(actual), digest)
PY
```

The [archived example](../cases/portable-python/evidence/portable-20261123.json)
records 175 bytes with SHA-256
`ce533572bfe8e8896c6f8ed4103db537233a435727bbeedfad32d397d4bf75ed`.
This checks native execution and the local command-line interface (CLI).
The first follow-up adds a real MCP session and checks the prime counts
by a second method.

## Pick one follow-up

| Task | What to check | Evidence to share |
| --- | --- | --- |
| [#2 · Portable Python](https://github.com/polisplexity/hpc-mcp/issues/2) | In a Linux environment with the [candidate dependencies](../requirements.txt) installed, run `python3 -m tools.check_portable_job` from the root. The [verifier](../tools/check_portable_job.py) uses local stdio and trial division. | Compare CLI and MCP hashes. Distinguish exit 7, missing output after exit 0, timeout and rejection of a changed input digest. |
| Review a calculation offline | Recalculate the eight [order rows](../cases/ssh-r-environment/orders.csv) by multiplying units by unit price in cents and grouping by region. | Compare your subtotals and total with the [R pilot](../cases/ssh-r-environment/README.md). Label this an independent arithmetic check. |
| [PR #20 · Lost reply](https://github.com/polisplexity/hpc-mcp/pull/20) | Review the November Docker recovery trace. Follow one request UUID through the dropped response, retry, container events and download. | Identify the evidence for one start and a matching file digest, or pinpoint the missing record. Cite the revision. This feature is outside alpha.3. |
| [#3 · Site-managed Slurm](https://github.com/polisplexity/hpc-mcp/issues/3) | Compare the [lab evidence](../cases/portable-python/SLURM.md) with the issue checklist. Only run jobs on an authorized system. | Identify gaps or provide a native and MCP comparison with accounting, interrupted submission, retry, failure and permitted denial checks. Distinguish a Docker lab from a site queue. |

## Check the large file offline

The [storage example](../cases/ssh-r-environment/STORAGE.md) repeats the
eight synthetic orders 8,192 times. From the repository root, use Python
to rebuild the expected CSV in memory. This checks the arithmetic, row
order and byte format. A live download requires a separate SSH test.

```sh
python3 -I -B - <<'PY'
import csv, hashlib
from pathlib import Path
with Path("cases/ssh-r-environment/orders.csv").open(encoding="ascii", newline="") as f:
    orders = list(csv.DictReader(f))
result = bytearray(b"region,units,unit_price_cents,revenue_cents\n")
total = 0
for order in orders * 8192:
    units, price = int(order["units"]), int(order["unit_price_cents"])
    total += units * price
    result.extend(f'{order["region"]},{units},{price},{units * price}\n'.encode("ascii"))
print(len(orders) * 8192, total, len(result), hashlib.sha256(result).hexdigest())
PY
```

Expect 65,536 rows, 411,156,480 cents and 1,146,924 bytes. The SHA-256 is
`1e551cb2446e45841a65fb51a6e7c8788df175cc7ed9422c1e0f4dc5bdb8e4e3`.

## Review a lost reply

Use the [archived November pilot](https://github.com/polisplexity/hpc-mcp/tree/fc39e93e32ccb939704611202b0e34871b8f7eb9/cases/ssh-r-environment/evidence/cimat-recovery-20261124)
from [PR #20](https://github.com/polisplexity/hpc-mcp/pull/20). This task
requires no cluster access.

1. In `submit/mcp.jsonl`, find the request ID and the response withheld
   by the relay. Which part of the system knew the job had started?
2. In `recover/mcp.jsonl`, check the repeated request against the original
   manifest, environment and request ID. Compare the native container ID.
3. In `record.json`, count starts for that request and check the exit code.
   Compare the downloaded file digest with the offline calculation above.

Report the result as a review of historical evidence. The December
candidate also checks a saved digest of the complete result after cleanup.
The earlier trace cannot establish that later behavior.

## Read a development scheduler record

Inspect the [November Docker lab record](../cases/portable-python/evidence/slurm-cimat-docker-20261123.json)
from a local checkout with Python 3.10 or later. This exercise reads a
saved file and sends no jobs.

```sh
python3 -I -B - <<'PY'
import json
from pathlib import Path
data = json.loads(Path("cases/portable-python/evidence/slurm-cimat-docker-20261123.json").read_bytes())
print(data["environment"], data["preflight"]["version"])
print("Accepted before disconnect", data["accepted_before_disconnect"]["accounting_allocations"])
print("No acceptance evidence", data["no_evidence_of_acceptance"]["state"])
print("Deliberate failure", data["failed"]["native_exit_code"])
pair = data["concurrent_requests"]
for name in ("shared_request", "distinct_request"):
    print(name, pair[name]["native_id"], pair[name]["accounting_allocations"])
PY
```

Look for a single allocation after acceptance, an unknown state when
acceptance was uncertain, and exit status `7:0` for the deliberate failure.
The shared and distinct requests should have different native IDs and
one allocation each. Explain why a visible partition in this Docker lab
does not establish access to an institutional queue.

## Assess site access from documentation

For [issue #3](https://github.com/polisplexity/hpc-mcp/issues/3), compare
the CIMAT account and Docker entries in the [November test record](../MASTER_TEST_RECORD.md#24-november-2026--earlier-pilots)
with the [Slurm profile requirements](../cases/portable-python/SLURM.md#configure-an-approved-allocation).
You can complete this review offline.

| Question | Evidence to look for |
| --- | --- |
| Who granted access to the queue? | Site approval covering the account, partition and resource limits. |
| Can the worker use the staged files? | A private state directory shared at the same path on the login and compute nodes. |
| Did a retry create a second job? | A saved request ID, a matching scheduler allocation and final accounting recovered by another client. |

For each row, state whether the evidence covers a development lab, a
site-managed queue or neither. A missing command in one login session
leaves access unresolved. Report gaps without naming users, hosts,
partitions or directories. Keep authorization documents private.

## Compare two independent runs

Repeat the first local exercise in two fresh shells on the same revision.
Keep the two output directories separate. Compare the prepared manifest
digest, the decoded result, its byte count and SHA-256. New calculations
should have different job IDs. Report the number of runs, matching fields
and any unexplained differences.

For a recovery review the question changes. Within one recovery attempt,
the client must reuse its original request ID. Check the backend events
and accounting for a single start or allocation. Matching output bytes
alone cannot tell you how many times a calculation ran. This part needs
a recoverable profile or a saved trace. Label which one you reviewed.

## Report a result

Check earlier reports and add one focused finding to the existing issue or
PR where applicable. Use the [contribution guide](../CONTRIBUTING.md) for changes.

- Record the revision, OS, runtime versions, profile, commands and requested limits.
- Give the expected result, observation, exit status, byte count and hashes.
  Include a minimal failing case or the exact point where verification stopped.
- Label fresh runs, simulations and reviews of archived evidence separately.
  A lost direct response leaves execution uncertain. Repeating it can run the job twice.
- Share only reviewed, permitted excerpts. Omit credentials, account and host
  details, private paths and raw logs containing personal or restricted data.
