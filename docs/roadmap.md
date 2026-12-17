# HPC MCP roadmap

**[Road to 1.0](road-to-1.0.md)** · [Two public checklists](https://github.com/polisplexity/hpc-mcp/milestone/1)

The seven stages for 1.0 build on the ten RC1 acceptance steps recorded below.

[Install the candidate](../INSTALL.md#local-source-candidate) · [Try a local task](tasks.md) · [Test record](../MASTER_TEST_RECORD.md) · [Contribution guide](../CONTRIBUTING.md)

Can a researcher submit a calculation, close the client and retrieve the
right file without starting a second job? The answer depends on the execution
profile. The [v0.1.0-rc.1 candidate](https://github.com/polisplexity/hpc-mcp/releases/tag/v0.1.0-rc.1)
demonstrated this recovery with R in Docker over SSH and with a Slurm
laboratory. A direct Python call can leave the outcome unknown if the
client loses the reply.

The project follows two lines of work. The technical tests below check
execution and recovery on an authorized computer. The [open project](#how-to-contribute)
provides reproducible examples, results and tasks for independent review.
HPC MCP prepares jobs, runs them and verifies outputs. The calling application
selects the calculation and interprets the result. Coordination across
products is outside this [proposed job contract](rfc/0001-hpc-job-contract.md).

## Acceptance plan for the candidate

**Nine of ten steps passed in the tested environment.** Step 09 records an
access limitation. The institutional queue still needs its own validation.
The [results for both rounds](validation/cimat-2026-12-16.json) include
the input revision, checksums, observed outcomes and the scope of each test.

| Step | User outcome | Evidence required | 16 December 2026 |
| --- | --- | --- | --- |
| 01 | Install on a clean Linux client | Verify archive, files and pinned dependencies. Run the full offline suite and identify simulated and replayed checks. | Passed |
| 02 | Reach an approved computer and distinguish failures | Verify the same installation on the node. Compare [Python jobs](../cases/portable-python/README.md) locally and over SSH, including program failure, timeout and missing output. | Passed |
| 03 | Get the same answer through MCP | Compare native output, manifest identity and every output byte in two independent local and SSH sessions. | Passed |
| 04 | Reuse a [Python environment](../cases/ssh-environment/README.md) | Pin DuckDB, run three CSV inputs twice, verify all six receipts and independent sums against one installation ID. | Passed |
| 05 | Repeat an [R calculation](../cases/ssh-r-environment/README.md) | Record the actual runtime. Verify reuse of the pinned Docker image without network access and two correct regional summaries totaling 50,190 cents each. | Passed |
| 06 | Retrieve a [large file](../cases/ssh-r-environment/STORAGE.md) from a fresh client | Recalculate all 65,536 rows. Check 1,146,924 bytes and SHA-256, repeat the download and preserve any valid destination. | Passed |
| 07 | Recover a job after losing the reply | Repeat the original request ID from another session. Require exactly one container start, one verified result after cleanup and rejection of a changed request. | Passed |
| 08 | Check [Slurm](../cases/portable-python/SLURM.md) in a Docker lab | Verify one allocation per dispatched request across retries, interruption, failure and cancellation of a test job. Match the final scheduler record. | Passed in the Docker lab |
| 09 | Establish the scope of managed Slurm access | Require an authorized account, partition and shared storage. Verify a job and recover it from a second client. Record the limitation if access is unavailable. | Scope reviewed. Site queue unverified |
| 10 | Reproduce the candidate | Repeat the checks twice on identical code, including recovery without duplicate execution in each round. Supply checksums, dependencies, instructions, failures and a verdict per profile. | Passed for the tested profiles |

## Choose an execution profile

| Execution profile | What the examples demonstrate | Limit of the evidence |
| --- | --- | --- |
| [Local Python](../cases/portable-python/README.md) | Validate the inputs, run a trusted program and compare the result with a native calculation. | The client machine supplies the computing power. |
| [Direct SSH](../cases/portable-python/README.md) | Run Python on an approved remote account and distinguish a failed program from a missing output. | A lost reply can leave the outcome unknown. |
| [Managed Python](../cases/ssh-environment/README.md) | Prepare a pinned DuckDB installation and run a sequence of jobs in it. | A repeated batch starts new calculations. |
| [Managed R](../cases/ssh-r-environment/README.md) | Use a pinned Rocker image and [retrieve a stored file](../cases/ssh-r-environment/STORAGE.md) from another session. | [Lost-reply recovery](../cases/ssh-r-environment/RECOVERY.md) requires a detached job, a saved request ID and trusted private storage. |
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
This small check tests correctness and transport. It gives no estimate
of speedup or cluster capacity.

One MCP session installed DuckDB 1.4.5 on CIMAT and a second reused it.
The three synthetic order files produced 48,941, 97,973 and 146,921 units
in each round. All six results matched an independent CSV calculation.
Two R 4.5.2 runs on the same cached Rocker image each returned the same
198 bytes. The eight synthetic orders totaled 50,190 cents. A separate
test on the same Docker launch path saw only the loopback interface.

Two fresh clients each retrieved the regional summary and a 65,536-row CSV by reference. Both
downloads matched the independent calculation byte for byte. Repeating
the transfer preserved the first valid files. [Check the arithmetic
offline](tasks.md#check-the-large-file-offline).

In a separate test, a local relay withheld the successful submission reply
for a detached Docker R job on CIMAT. A second client queried the saved
request ID, found the completed job and repeated the original submission.
Docker recorded one start for that request. A fresh client retrieved the
same CSV after container cleanup. The node and SSH service remained
available. [Review the earlier pilot](tasks.md#review-a-lost-reply).

The candidate also ran on Slurm 26.05.5 in an isolated Docker lab at
CIMAT. Accounting showed five completed jobs, one deliberate failure and
one confirmed cancellation. Two clients submitting the same request
received a single allocation. A fresh client recovered the accepted job
after an interrupted reply. A request interrupted before dispatch remained
unknown with zero allocations. [Read an earlier lab record](tasks.md#read-a-development-scheduler-record).

The assigned SSH session outside Docker had no Slurm clients on its
command path. The available records did not establish a site allocation,
an approved partition or a shared state directory for this account.
No jobs were sent to a site-managed queue. Access remains unverified.
[Review the access requirements](tasks.md#assess-site-access-from-documentation).

Two independent final rounds used the same source archive and fresh
clients. Each round ran all 15 offline checks on both Linux installations,
including 80 tests with no skips per installation. The offline suite
includes simulations and eight replays of archived evidence. Separate
live checks repeated the demand, DuckDB, R, retrieval, recovery and
Slurm lab cases. In each round the detached R job started once and
returned the expected 1,146,924 bytes after the relay withheld the reply.
Each lab recorded seven allocations and was removed after the tests.
All 30 historical files retained their original hashes.
[Compare two independent runs](tasks.md#compare-two-independent-runs).

## When to rely on a result

- **Direct execution.** A successful response must match the prepared inputs,
  requested resources and output bytes. If the response is lost and there is
  no durable job identity, record the outcome as unknown. Retrying can run
  the calculation twice.
- **Recoverable execution.** Recover the original request using backend
  evidence. A scheduler simulation, a real Slurm installation in a Docker
  lab and a site-managed queue each require their own evidence.
- **Candidate and release.** Mark each route as verified, failed or untested
  for a specific build and environment. The release candidate covers trusted programs
  and synthetic data with one CPU per job. Broader portability requires
  independent reproduction on another authorized system.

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
