# HPC MCP master test record

## 16 December 2026 · Release candidate v0.1.0-rc.1

[Ten acceptance steps](docs/roadmap.md#acceptance-plan-for-the-candidate)
· [Machine-readable results](docs/validation/cimat-2026-12-16.json)
· [Tested source archive](https://github.com/polisplexity/hpc-mcp/releases/tag/v0.1.0-rc.1)

The two clean Linux installations used the same 141 files and 30 pinned
wheels. Each final round ran 15 offline checks on both installations,
including 80 unit tests with no skips, simulations and eight replays.
The separate live tests used direct MCP clients, synthetic data and one
CPU per job. Each round started fresh clients and used a new request ID
for each independent job. Retries kept the original ID.

| Check | Round A | Round B |
| --- | --- | --- |
| Python over local and SSH profiles | Four identical 73-byte outputs | Four identical 73-byte outputs |
| Managed Python | Six DuckDB results, one installation | Six DuckDB results, one installation |
| R 4.5.2 on Docker | Two 50,190-cent summaries | Two 50,190-cent summaries |
| Lost reply to a detached R submission | One start, 1,146,924 bytes retrieved | One start, 1,146,924 bytes retrieved |
| Slurm 26.05.5 in a Docker lab | Five completions, one deliberate failure, one cancellation | Five completions, one deliberate failure, one cancellation |
| Site-managed Slurm | No jobs submitted | No jobs submitted |

The relay withheld the first successful submission reply while SSH and
the node stayed available. After container cleanup, the recovered CSV
matched the independently computed SHA-256
`1e551cb2446e45841a65fb51a6e7c8788df175cc7ed9422c1e0f4dc5bdb8e4e3`.
The lab exercise interrupted the MCP server while Slurm stayed up.
Access to an institutional queue is still [unverified](https://github.com/polisplexity/hpc-mcp/issues/3).
These runs cover correctness and recovery for the tested profiles.
They give no estimate of production capacity or resilience to a node outage.

## 24 November 2026 · Earlier pilots

| Scope | Status | Evidence boundary |
|---|---|---|
| CIMAT account and remote execution | Rechecked 2026-11-23 | SSH authenticated. Python 3, Docker and Open MPI were visible. Slurm and PBS client commands were absent in the checked login shell and usual binary paths on this node. Tests use the authorized SSH and Docker access. |
| Probe, prepare and reuse a Python environment on CIMAT | Agent verified over direct SSH | Hermes inspected the account, installed a hash-locked DuckDB 1.4.5 wheel, ran three CSV jobs, and repeated the batch with the same installation ID. Six process receipts succeeded and the artifact hashes matched across both batches. The [trace](cases/ssh-environment/evidence/cimat-hermes-20261124/mcp.jsonl), [verified record](cases/ssh-environment/evidence/cimat-hermes-20261124/record.json) and [reproduction instructions](cases/ssh-environment/README.md) cover the run. |
| Discover, run and reuse R on CIMAT | Agent verified over SSH and Docker | Hermes found no native Rscript, pulled the pinned Rocker image and reused it in two verified jobs. Each job returned the same eight-row CSV summary and output hash. [Trace and audited Docker exits](cases/ssh-r-environment/README.md#cimat-acceptance-on-november-24-2026). |
| Read a node-resident CSV and verify a persistent output on CIMAT | Agent verified over SSH and Docker | Hermes reused Rocker R 4.5.2 and ran the same R script against an 819,230-byte CSV already on the node. The agent verified the stored result by reference. A separate SSH audit recomputed all 65,536 rows, and a new MCP session resolved the same reference. [Storage case, trace and record](cases/ssh-r-environment/STORAGE.md). |
| Recover a large saved R output from a second Hermes session | Agent verified over SSH and Docker | One Hermes session stored a 1,146,924-byte CSV on CIMAT. A separate session verified and downloaded the actual file through MCP. The source, the client file and the independently generated result matched by SHA-256. [Save and fetch traces](cases/ssh-r-environment/STORAGE.md#recover-a-large-output-from-another-hermes-session). |
| Recover a detached Docker R job after losing its submit acknowledgment | Agent verified on CIMAT over SSH | The trace relay withheld the Docker submit response from Hermes. A second session retried the original UUID and downloaded the result. A separate Docker observer recorded exactly one start, and the recovered CSV hash matched the file on CIMAT and the expected output. [Trace and Docker events](cases/ssh-r-environment/RECOVERY.md). |
| OLDT worker and artifact contracts | Documented upstream | [OLDT Data Factory](https://github.com/polisplexity/open-local-digital-twin/blob/main/docs/DATA_FACTORY_REMOTE_SERVER_CONFIGURATION.md) documents portable dispatch and artifact flow. |
| Inventory metadata | Local verification | The registry and generated inventory can be checked with the included validator. |
| Fixed CIMAT CPU workload | Native passed | [Native receipt](cases/cimat-guanajuato/evidence/native-cpu-20261122.json) records local and remote byte parity and sum 333338333350000. |
| Fixed CIMAT CPU workload via MCP stdio | MCP passed | [MCP receipt](cases/cimat-guanajuato/evidence/mcp-cpu-20261122.json) records matching native/MCP outputs and an out-of-scope target rejection. The first harness attempt received a valid text result without structuredContent. The client now accepts a JSON text block, and the tool advertises a structured return. |
| Portable Python job via CLI and MCP stdio | Local and CIMAT SSH passed | [Portable job evidence](cases/portable-python/evidence/portable-20261123.json) records byte parity with a native comparator, exit 7, exit 0 with missing output, timeout, input rejection, and a separately supplied program. Both workers used Python 3.10.12. The successful SSH run used one CPU in its affinity, a 128 MiB address-space ceiling and a 10-second wall timeout. |
| Slurm submission and recovery in development | Passed | [Slurm laboratory evidence](cases/portable-python/evidence/slurm-lab-20261123.json) records native CLI, the pinned Silogen MCP provider, Polisplexity MCP, exit 7, a denied preflight, and recovery of exactly one allocation after losing the acknowledgment. An interrupted request with no evidence stayed unknown. |
| Slurm in Docker at CIMAT | Passed | [CIMAT Docker evidence](cases/portable-python/evidence/slurm-cimat-docker-20261123.json) records controller, worker and accounting tests with Slurm 26.05.5. Two simultaneous requests sharing a UUID produced a single allocation. A different UUID produced its own job, and a conflicting manifest was rejected. |
| Slurm build and check from a clean public checkout | Passed | [Clean checkout receipt](cases/portable-python/evidence/slurm-github-recipe-20261123.json) binds the OCI image to the GitHub source revision and confirms native, MCP, recovery, and concurrent submission checks on the CIMAT Docker host. |
| Independent workload in Codex | Passed | [Client evidence](cases/portable-python/evidence/slurm-clients-20261123.json) records matching native bytes, actual MCP exchanges and final claims from a fresh Codex session. |
| Independent workload in Hermes Agent | Passed on CIMAT Docker | [Hermes evidence](cases/portable-python/evidence/hermes-agent-20261123.json) and the [MCP trace](cases/portable-python/evidence/hermes-agent-mcp-20261123.jsonl) correlate prepare, submit, terminal Slurm accounting, the verified artifact and the final agent answer. The disabled server produced an unavailable answer with zero calls. [Earlier attempts](cases/portable-python/evidence/slurm-clients-20261123.json) remain recorded. |
| Fixed-grid Open MPI with 1, 2 and 4 processes | Passed on CIMAT Docker | [MPI stencil report](cases/mpi-stencil/README.md) and [recorded samples](cases/mpi-stencil/evidence/cimat-mpi-20261123.json) verify CPU accounting, matching field digests and analytic correctness. The four-rank median was 2.59× faster in the kernel and 1.37× faster through the launcher than one rank. The case fits the existing single-node allocation. |
| LAMMPS copper molecular dynamics with 1, 2 and 4 processes | Passed on CIMAT Docker | [Copper report](cases/mpi-copper/README.md) and [recorded samples](cases/mpi-copper/evidence/cimat-lammps-20261124.json) verify Slurm CPU accounting, atom conservation and thermodynamic agreement. Four ranks gave 3.65× integration speedup at 91% parallel efficiency. |
| LAMMPS checkpoint handoff with two MPI processes | Passed on CIMAT Docker | [Checkpoint report](cases/mpi-copper/README.md#checkpoint-and-restart) and [recorded evidence](cases/mpi-copper/evidence/cimat-lammps-checkpoint-20261124.json) verify a 181,128-byte checkpoint at step 70, agreement with the continuous run through step 140, and rejection of altered input before Slurm allocation. |
| Cancel a running LAMMPS job in Hermes Agent | Agent verified on CIMAT Docker | [Agent trace](cases/mpi-copper/evidence/cimat-hermes-mpi-cancel-20261124.jsonl) and [independent audit](cases/mpi-copper/evidence/cimat-hermes-mpi-cancel-20261124.json) show actual agent submit, running observation, cancellation, terminal confirmation, repeat cancellation, and rejection of an unknown UUID. The audit saw two LAMMPS processes before cancellation and zero after it. |
| Prepare and run a three-temperature LAMMPS sweep in Hermes Agent | Agent verified on CIMAT Docker | [Agent trace](cases/mpi-copper/evidence/cimat-hermes-copper-sweep-20261124.jsonl) and [verified record](cases/mpi-copper/evidence/cimat-hermes-copper-sweep-20261124.json) show recipe discovery, three parameterized manifests, verified artifact retrieval, and three native Slurm allocations for four submit calls. Separate native runs reproduced the thermodynamic results. |
| Site-managed Slurm and applied cases | As required by workloads | Qualify a site-managed queue when a workload calls for it. See the [Slurm qualification issue](https://github.com/polisplexity/hpc-mcp/issues/3) and [RFC 0001](docs/rfc/0001-hpc-job-contract.md). |

Record each actual run with source revision, execution route, recipe and input
hashes, resource allocation, provider/worker job ID, timestamps, captured exit
status, checksums and review of outputs and claims. Keep failed and partial
attempts visible. State whether each resource measurement covers the job, a
shared device or the complete node.

A verifier using MCP stdio establishes the tool behavior. Agent validation
requires a recorded agent tool exchange and agreement with independent
execution evidence. The MPI scaling comparisons and checkpoint handoff used MCP
verifiers.
