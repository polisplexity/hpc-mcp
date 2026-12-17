# Polisplexity HPC MCP

Polisplexity HPC MCP connects Model Context Protocol (MCP) clients to
high-performance computing resources. Submit a trusted calculation to
an authorized computer, check its status and verify the files you receive.

**[Release candidate v0.1.0-rc.1](https://github.com/polisplexity/hpc-mcp/releases/tag/v0.1.0-rc.1)**
· [Install on Linux](INSTALL.md#local-source-candidate)
· [Road to 1.0](docs/road-to-1.0.md)
· [Contribute a test](docs/tasks.md)

Follow the [engineering work](https://github.com/polisplexity/hpc-mcp/issues/22)
and [open project work](https://github.com/polisplexity/hpc-mcp/issues/23)
in the [1.0 milestone](https://github.com/polisplexity/hpc-mcp/milestone/1).
The [ten RC1 acceptance steps](docs/roadmap.md#acceptance-plan-for-the-candidate)
record the starting point for both.

On 16 December 2026, two independent rounds on an authorized CIMAT
computer tested Python over SSH, DuckDB, R in Docker and file retrieval.
In each round, a client lost the reply to a detached R submission. A new
client recovered the 65,536-row file. Docker recorded one start per request.
Slurm ran in an isolated Docker lab. **Site-managed Slurm remains unverified.**
See the [test record](MASTER_TEST_RECORD.md) for the scope and evidence.

## Run the local source candidate

Follow the [Linux setup and checks](INSTALL.md#local-source-candidate) to
verify the archive and run the offline suite. The package includes the
source, examples, tests, schemas and archived evidence. Local execution
and simulated recovery can be checked without a cluster or provider account.

## Earlier integration pilots

Use the [alpha installation and Hermes acceptance test](INSTALL.md#alpha-3-ssh-and-hermes-pilot) to
inspect an authorized SSH node, run R and retrieve the verified output from
a second Hermes session. The installation guide also includes the
[Slurm and Docker copper pilot](INSTALL.md#slurm-and-docker-copper-pilot).
Use the [managed SSH environment test](cases/ssh-environment/README.md) to
inspect an authorized Linux account, install a locked dependency and run and
repeat an independent batch through Hermes.
The [R over SSH case](cases/ssh-r-environment/README.md) lets Hermes discover
whether native R can run a job and reuse an approved Docker image when needed.
The [node storage case](cases/ssh-r-environment/STORAGE.md) runs that same
script against a dataset already on the SSH host and verifies the stored
result by reference.
The [SSH recovery test](cases/ssh-r-environment/RECOVERY.md) loses the
submit response and recovers the original Docker job in another Hermes
session.

Start with the [integration inventory](docs/INVENTORY.md), the
[CIMAT connectivity pilot](cases/cimat-guanajuato/README.md) and
[the portable Python case](cases/portable-python/README.md).
[RFC 0001](docs/rfc/0001-hpc-job-contract.md) proposes the broader interface.
[The master record](MASTER_TEST_RECORD.md) distinguishes access evidence from
MCP execution evidence.

## Reproduce the Slurm pilot

On a Linux x86-64 host with Git, Bash and an authorized Docker engine, run the
following from a checkout of this revision.

```sh
bash cases/portable-python/docker/build.sh
bash cases/portable-python/docker/check.sh > slurm-test.json
```

The [Docker recipe](cases/portable-python/SLURM.md#reproduce-from-a-clean-checkout)
describes the inputs, package versions, limits and expected receipt.
The [MPI heat stencil](cases/mpi-stencil/README.md) uses the same pilot to
compare one, two and four processes on four physical cores at CIMAT.
The [LAMMPS copper simulation](cases/mpi-copper/README.md) measures parallel
scaling for a larger materials-science workload on that pilot.

## Job contract

Try the [offline peak demand case](cases/portable-python/peak-demand/README.md)
to compare one calculation across native Python, the CLI and MCP, then
recover it from a second client after a simulated Slurm acknowledgement loss.

A job describes a program, inputs, runtime, requested resources and expected
outputs. A saved recipe is a convenient way to repeat that description. The
institutional profile supplies the authorized execution route and resource
limits. The scheduler or worker runs the job. HPC MCP returns the job
identity, observed state and artifact references. A client can use the same
interface with its own program and data.

The [copper temperature sweep](cases/mpi-copper/TEMPERATURE_SWEEP.md) shows
an agent preparing new jobs from an operator-approved recipe and reading
their verified JSON results.

### Choose a profile

The [job schema](schemas/job-v1.json) checks whether at least one profile
supports the runtime and resource combination. A manifest does not select
a profile. Call `hpc_prepare` with the intended profile to check its limits,
workspace inputs and paths. It returns the manifest digest, requested
resources and expected outputs. Preparation does not contact a scheduler
or confirm that a remote environment is available.

| Profile | Runtime | Maximum CPUs | Maximum MiB | Maximum seconds | Execution tool |
| --- | --- | ---: | ---: | ---: | --- |
| `local` | Python | 4 | 512 | 30 | `hpc_run` |
| `ssh` | Python | 1 | 128 | 15 | `hpc_run` |
| `ssh-env` | Managed Python | 1 | 1024 | 15 | `hpc_environment_run_batch` |
| `ssh-r` | Managed R | 1 | 1024 | 15 | `hpc_environment_run_batch` or `hpc_ssh_submit` for detached Docker jobs with referenced outputs |
| `slurm` | Python | 4 | 512 | 30 | `hpc_slurm_submit` |

Each job requests at least one CPU, 64 MiB and one second. File limits are
256 KiB per inline file and 32 MiB per [managed R reference](cases/ssh-r-environment/STORAGE.md).
The worker checks file relationships and hashes. The [receipt schema](schemas/result-v1.json)
checks the named profile and outcome. The client compares the receipt with
the prepared manifest and checks inline bytes against their digests.

### Interpret a response

| Field and value | Example | Next step |
| --- | --- | --- |
| `status: succeeded` | Exit 0 and all declared files present | Use verified outputs. |
| `status: missing_outputs` | Exit 0 with `result.json` unavailable | Inspect `unavailable_outputs`, file names and sizes. |
| `status: failed` | Exit 7, even if the program wrote a file | Inspect the exit code and logs. |
| `status: timed_out` | A sleeping process exceeded its wall time | Check the workload and time budget. The timeout takes precedence over the exit code. |
| `state: cancelled` | Slurm accounting reported `CANCELLED` | Keep the scheduler record. A worker receipt may be absent. |
| `state: unknown` | Submission acknowledgement was lost and accounting is unavailable | Preserve the request UUID and query the corresponding status tool again. |

On Linux with the [local dependencies](CONTRIBUTING.md#local-acceptance-checks),
run these examples from the repository root. The first command checks all
16 tool signatures over stdio and exercises local Python through the CLI
and MCP. Its JSON report includes the three negative worker outcomes.
The second command uses a simulated queue for cancellation, delayed
accounting and lost responses. Neither command submits a remote job.

```sh
python -B -m tools.check_portable_job
python -B -m unittest discover -s tests -p test_slurm_recovery.py -v
```

## Earlier client and scheduler tests

A portable Python job ran via CLI
and MCP on a local worker and an authorized CIMAT SSH profile. The
[Slurm profile](cases/portable-python/SLURM.md) also ran the job in a development
cluster and in a Docker development instance hosted at CIMAT. Both verified
recovery after interruption.
The independent workload passed in Codex and [Hermes
Agent](cases/portable-python/HERMES.md). Hermes also verified
[cancellation of a running MPI job](cases/mpi-copper/CANCELLATION.md).
The [master record](MASTER_TEST_RECORD.md) links the observations.
The catalog verifier needs Python 3.10 or later and the standard library.

```sh
python tools/validate_inventory.py
```

Original project material is offered under [MIT](LICENSE). See
[how to contribute](CONTRIBUTING.md).
