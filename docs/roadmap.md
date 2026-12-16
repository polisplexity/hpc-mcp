# HPC MCP roadmap

[Try a local task](tasks.md) · [Published test record](../MASTER_TEST_RECORD.md) · [Contribution guide](../CONTRIBUTING.md)

Can a researcher send a calculation to an authorized computer, close the
client and later retrieve the right file without running the calculation
twice? The answer depends on the execution profile. A Python job that
returns its result in one call and a queued job that survives a disconnect
need different tests.

The first target is a reproducible candidate for one approved environment.
The [proposed job contract](rfc/0001-hpc-job-contract.md) describes the interface.
HPC MCP handles job preparation, execution and results. The application
using it supplies the calculation and interprets the answer. Coordinating
different products is a separate project.

## What is available

The [alpha installation guide](https://github.com/polisplexity/hpc-mcp/blob/v0.1.0-alpha.3/INSTALL.md)
and [master test record](../MASTER_TEST_RECORD.md) document the November 2026
pilots, including managed Python, R, file retrieval and Slurm in a development
environment. [PR #20](https://github.com/polisplexity/hpc-mcp/pull/20)
proposes recovery of a detached Docker job after a lost reply. Its review
and the validation of a new build are separate steps.

| Execution profile | What the published examples demonstrate | Limit of the evidence |
| --- | --- | --- |
| [Local Python](../cases/portable-python/README.md) | Validate the inputs, run a trusted program and compare the result with a native calculation. | The client machine supplies the computing power. |
| [Direct SSH](../cases/portable-python/README.md) | Run Python on an approved remote account and distinguish a failed program from a missing output. | A lost reply can leave the outcome unknown. |
| [Managed Python](../cases/ssh-environment/README.md) | Prepare a pinned DuckDB installation and run a sequence of jobs in it. | A repeated batch starts new calculations. |
| [Managed R](../cases/ssh-r-environment/README.md) | Use a pinned Rocker image and [retrieve a stored file](../cases/ssh-r-environment/STORAGE.md) from another session. | Retrieving a finished file and recovering an unacknowledged submission are separate operations. |
| [Slurm](../cases/portable-python/SLURM.md) | Submit, monitor and recover work on development schedulers. | Access to an institutional queue remains unverified. |

## Candidate checks on 16 December 2026

The validation run used clean installations on a Linux client and an
authorized CIMAT node, followed by a direct SSH
comparison. Two fresh MCP sessions each ran the same synthetic demand
calculation locally and over SSH. All four outputs matched a native Python
reference, including the 73 output bytes. Of 22 three-hour intervals, the
largest was 17:00–20:00 at 1,116 kWh out of 5,437 kWh for the day.
The tested source archive includes changes after alpha.3. Its SHA-256 is
`e658e7fbed43abbaac25138420a72c901b717adc27f324d40d81f6e2f3b09167`.
The build and its acceptance records still need public review. A stable
release remains an open decision. This small check tests correctness and
transport. It gives no estimate of speedup or cluster capacity.

One MCP session installed DuckDB 1.4.5 on CIMAT and a second reused it.
The three synthetic order files produced 48,941, 97,973 and 146,921 units
in each round. All six results matched an independent CSV calculation.
Two R 4.5.2 runs on the same cached Rocker image each returned the same
198 bytes. The eight synthetic orders totaled 50,190 cents. A separate
test on the same Docker launch path saw only the loopback interface.

## Acceptance plan for the candidate

At this checkpoint, **five of ten steps passed**. Step **06** tests
retrieval of a large file from a fresh session.

| Step | User outcome | Evidence required | 16 December snapshot |
| --- | --- | --- | --- |
| 01 | Install on a clean Linux client | Verify archive, files and pinned dependencies. Run the full offline suite and identify simulated and replayed checks. | Passed on the working build |
| 02 | Reach an approved computer and distinguish failures | Verify the same installation on the node. Compare [Python jobs](../cases/portable-python/README.md) locally and over SSH, including program failure, timeout and missing output. | Passed on the working build |
| 03 | Get the same answer through MCP | Compare native output, manifest identity and every output byte in two independent local and SSH sessions. | Passed on the working build |
| 04 | Reuse a [Python environment](../cases/ssh-environment/README.md) | Pin DuckDB, run three CSV inputs twice, verify all six receipts and independent sums against one installation ID. | Passed on the working build |
| 05 | Repeat an [R calculation](../cases/ssh-r-environment/README.md) | Record the actual runtime. Verify reuse of the pinned Docker image without network access and two correct regional summaries totaling 50,190 cents each. | Passed on the working build |
| 06 | Retrieve a [large file](../cases/ssh-r-environment/STORAGE.md) from a fresh client | Recalculate all 65,536 rows. Check 1,146,924 bytes and SHA-256, repeat the download and preserve any valid destination. | Next |
| 07 | Recover a job after losing the reply | Repeat the original request ID from another session. Require exactly one container start, one verified result after cleanup and rejection of a changed request. | Pending |
| 08 | Check [Slurm](../cases/portable-python/SLURM.md) in a Docker lab | Verify one allocation per request across retries, interruption, failure and cancellation of a test job. Match the final scheduler record. | Pending |
| 09 | Establish the scope of managed Slurm access | Require an authorized account, partition and shared storage. Verify a job and recover it from a second client. Record the limitation if access is unavailable. | Access unconfirmed |
| 10 | Reproduce the candidate | Repeat the checks twice on identical code, including recovery without duplicate execution in each round. Supply checksums, dependencies, instructions, failures and a verdict per profile. | Pending |

## When to rely on a result

- **Direct execution.** A successful response must match the prepared inputs,
  requested resources and output bytes. If the response is lost and there is
  no durable job identity, record the outcome as unknown. Retrying can run
  the calculation twice.
- **Recoverable execution.** Recover the original request using backend
  evidence. A scheduler simulation, a real Slurm installation in a Docker
  lab and a site-managed queue each require their own evidence.
- **Candidate and release.** Mark each route as verified, failed or untested
  for a specific build and environment. A successful candidate review still
  leaves the decision to integrate changes and publish a version. Broader
  portability needs independent reproduction on another authorized system.

## How to contribute

1. For [issue #2](https://github.com/polisplexity/hpc-mcp/issues/2), reproduce
   the portable Python case. Compare a native run with MCP and report how
   invalid inputs and missing outputs were handled.
2. For [issue #3](https://github.com/polisplexity/hpc-mcp/issues/3), provide
   authorized Slurm evidence covering native and connector execution, lost
   replies, failures, denied submission and accounting. A single successful
   allocation covers only part of that issue.
3. Review the recovery evidence in [PR #20](https://github.com/polisplexity/hpc-mcp/pull/20).
   Compare the worker's record with the returned bytes. Follow the
   [contribution guide](../CONTRIBUTING.md) and exclude credentials, private
   connection settings and data that cannot be shared.
