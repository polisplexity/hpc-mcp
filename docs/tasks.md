# Contribute to HPC MCP

Can you verify the exact file a computation produced? Start by comparing a
native Python run with a local HPC MCP receipt. A receipt records the job,
its exit status and the files it returned. You can do this exercise offline
with Python alone. See the [roadmap](roadmap.md) for the wider plan.

The commands below use files from `main` at `8bd9e00`, which has the
same source tree as the `v0.1.0-alpha.3` tag. The
[master test record](../MASTER_TEST_RECORD.md) describes historical pilots.
The December 2026 working build includes later changes under separate evaluation.
Report the revision you actually tested. Its results apply to that build.

## First task · Compare a local result byte for byte

Use a clean checkout on Linux with Python 3.10 or later. Record the Git
revision with `git rev-parse HEAD`. From the repository root, review the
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
| [#2 · Portable Python](https://github.com/polisplexity/hpc-mcp/issues/2) | In a Linux environment with the [MCP dependency](../cases/cimat-guanajuato/requirements-mcp.txt) and `jsonschema` installed, run `python3 -m tools.check_portable_job` from the root. The [verifier](../tools/check_portable_job.py) uses local stdio and trial division. | Compare CLI and MCP hashes. Distinguish exit 7, missing output after exit 0, timeout and rejection of a changed input digest. |
| Review a calculation offline | Recalculate the eight [order rows](../cases/ssh-r-environment/orders.csv) by multiplying units by unit price in cents and grouping by region. | Compare your subtotals and total with the [R pilot](../cases/ssh-r-environment/README.md). Label this an independent arithmetic check. |
| [PR #20 · Lost reply](https://github.com/polisplexity/hpc-mcp/pull/20) | Review the proposed Docker recovery trace. Follow one request UUID through the dropped response, retry, container events and download. | Identify the evidence for one start and a matching file digest, or pinpoint the missing record. Cite the PR revision. This feature is outside alpha.3. |
| [#3 · Site-managed Slurm](https://github.com/polisplexity/hpc-mcp/issues/3) | Compare the [lab evidence](../cases/portable-python/SLURM.md) with the issue checklist. Only run jobs on an authorized system. | Identify gaps or provide a native and MCP comparison with accounting, interrupted submission, retry, failure and permitted denial checks. Distinguish a Docker lab from a site queue. |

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
