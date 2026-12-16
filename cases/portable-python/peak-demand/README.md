# Recover a peak demand calculation

Three synthetic sites report their hourly energy use for one day. Which
consecutive three hours consumed the most electricity across all sites?
The [program](peak.py) maintains a rolling total. The [verifier](../../../tools/check_peak_demand.py)
independently sums all 22 candidate windows from the [readings](hourly.csv).

## Run the offline case

Use Linux, the [local dependencies](../../../CONTRIBUTING.md#local-acceptance-checks)
and a temporary directory that allows executable files. Run the command
from the repository root.

```sh
python -B -m tools.check_peak_demand
```

The expected interval starts at 17:00 and ends at 20:00. The three hourly
totals are 348, 386 and 382 kWh. They sum to **1,116 kWh** out of 5,437 kWh
for the full day. The output is a 73-byte JSON file including its final
line feed.

```json
{"day_kwh": 5437, "peak_kwh": 1116, "start_hour": 17, "window_hours": 3}
```

The [manifest](job.json) pins both input files by SHA-256. The report
includes the canonical manifest digest and the digest of each output.
All four output digests must match
`78260316e161b09ddcba3fc95d48407e7955db511240969fff350a146c5f0439`.

## What the two clients observe

1. The verifier runs Python directly, then runs the job through the CLI
   and a local MCP server over stdio. Each route must produce the same bytes.
2. The first MCP client submits the same manifest with a fresh UUID to the
   Slurm profile. A [local scheduler simulation](queue_stub.py) runs the
   generated Python runner, withholds the allocation ID and delays the
   accounting record. The client receives `unknown` and no receipt.
3. The first client and server exit. A second client starts a new server
   with the same state directory. The request is still `unknown` despite
   the presence of a receipt on disk.
4. The simulation exposes the successful accounting record. The second
   client retries the original UUID, checks status and reads `peak.json`.
   The original receipt, allocation ID and file digest must agree. The
   simulation logs each `sbatch` invocation and runner launch independently
   of the client. Two MCP submit calls must result in one
   `sbatch` invocation and one runner launch.

The programs, file checks and MCP sessions run locally. Allocation,
acknowledgement loss and accounting are simulated. This case uses no
cluster, SSH connection or model provider. Its temporary state is removed
after the check. The JSON report goes to standard output.
