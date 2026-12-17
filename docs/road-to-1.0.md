# HPC MCP · Road to 1.0

[GitHub milestone](https://github.com/polisplexity/hpc-mcp/milestone/1) · [Engineering checklist](https://github.com/polisplexity/hpc-mcp/issues/22) · [Open project checklist](https://github.com/polisplexity/hpc-mcp/issues/23) · [RC1 test record](roadmap.md#acceptance-plan-for-the-candidate)

**Goal.** A researcher can install a specific release on Linux, run a trusted
calculation on an authorized computer and verify the resulting files. If a
reply is lost, the client can tell whether it can recover the original job
or needs help from the operator. A second researcher can reproduce a
published example and report a discrepancy without access to the first site.

**Starting point on 16 December 2026.** Two of the 14 work items have
evidence, T1 and O1. [RC1](https://github.com/polisplexity/hpc-mcp/releases/tag/v0.1.0-rc.1)
remains the public candidate. The two checklists above track completed work.
The next pair covers the interface that callers rely on and the first
contribution a researcher can make.

## Seven stages, two lines of work

The two columns can progress independently. Each row pairs a technical
result with a way for others to check or use it. If a site test is blocked,
continue the local tests and documentation. Record the specific missing
evidence on the affected item.

| Stage | Engineering · [#22](https://github.com/polisplexity/hpc-mcp/issues/22) | Open project · [#23](https://github.com/polisplexity/hpc-mcp/issues/23) |
| --- | --- | --- |
| 1. Establish the baseline | **T1** Rebuild RC1 from Git and from the published ZIP. Verify both distributions, install in an empty environment and run the full offline suite. | **O1** Publish both checklists, link the earlier ten checks and give contributors a place to report portable and scheduler results. |
| 2. Agree on the interface | **T2** Map the 16 RC1 tools to their inputs, responses, errors, resource limits and retry rules. Add executable compatibility tests for the supported tools. | **O2** Supply reproduction, bug and change templates. Complete a sample report using the [175-byte exercise](tasks.md) on Linux without a cluster account. |
| 3. Trust a result | **T3** Match each receipt to its request and declared files. Reject malformed identity or timing fields, contradictory outcomes, swapped objects, wrong sizes and altered bytes. Keep valid earlier examples readable. | **O3** Explain how to review a change, triage a report and remove sensitive data. Test the checklist on synthetic examples. Confirm any private reporting channel before recommending it. |
| 4. Recover after a failure | **T4** Cover interruption before and after dispatch, retry from another client, concurrent duplicate submissions, delayed accounting and uncertain cancellation. Check the backend for a single start or allocation. Retain uncertainty if evidence is missing. | **O4** Provide a versioned reproduction procedure and a report format. Compare a fresh local report with the reference. Record independent submissions separately with the environment tested. |
| 5. Operate and upgrade | **T5** Test boundary values for CPU, time, memory and file size per profile. Rehearse interrupted transfers, cleanup, upgrade and rollback on disposable copies. Retain unresolved job state and valid downloads. | **O5** Publish the proposed support matrix, compatibility rules, operator recovery steps, dependency policy and changes from RC1. Document how to return to the previous version without losing records. |
| 6. Prepare the distribution | **T6** Check Linux on CPython 3.10 and 3.12 as separate targets. Build twice from the same revision, compare every distribution byte, check the dependency inventory and reinstall without a package index. | **O6** Follow the guide on a clean extraction. Check local links, inputs, example outputs, licensing and package contents. Provide a path for contributors who only have a laptop. |
| 7. Decide on release | **T7** Freeze the source archive and repeat the acceptance procedure below twice on that exact build. Investigate every unexplained discrepancy. | **O7** Assemble release notes, a profile-by-profile verdict, reviewed evidence, known limitations and remaining issues. Record a release or hold decision and the revision it covers. |

## Which capabilities can qualify

| Profile | Evidence required for a support claim | Boundary |
| --- | --- | --- |
| Local and direct SSH Python | Compare native, CLI and MCP results, including nonzero exit, missing files, timeout and rejection before launch. | A lost synchronous reply can leave the job uncertain. Repeating the call can start another job. |
| Managed Python over SSH | Verify the approved dependency lock, reuse one installation across sessions and match three independent CSV totals twice. | Repeating a batch can repeat completed work. |
| R in Docker over SSH | Verify the image, two summaries, preserved downloads and recovery of one detached job by its original request ID. | Requires trusted state and stored results. Native R needs its own evidence. |
| Slurm in a Docker lab | Verify native accounting, conflicting requests, lost replies and cancellation of an owned test job. | Development profile. A lab pass applies only to the lab. |
| Site-managed Slurm | [Issue #3](https://github.com/polisplexity/hpc-mcp/issues/3) requires an authorized allocation, partition, shared state and a separate comparison with site accounting. | **Unverified.** Keep this profile outside the supported set until its own checks pass. |

The proposed 1.0 scope is trusted single-CPU work in the first three rows.
A failure there holds the affected release decision. A multi-site claim
requires independent evidence from another authorized environment. A
second run by the project team or a CI job counts as an internal check.
Scaling, GPU performance and coordination across other products are
outside this plan.

## Evidence for the release decision

1. Identify one immutable archive by SHA-256. Verify its manifest, dependencies,
   clean installation, supported Python versions and migration from RC1.
   A change to a distributed file creates a new candidate and requires
   renewed verification of the final bytes.
2. Each round uses new clients and private job directories. Run at least
   15 offline checks and 80 tests with no skips on the client and authorized
   host. Keep simulations and archived replays separate from live execution.
3. Compare all 22 windows in the [electricity example](../cases/portable-python/peak-demand/README.md).
   For the same inputs, expect 1,116 kWh from 17:00 to 20:00. Verify the
   [65,536-row CSV](tasks.md#check-the-large-file-offline) independently.
   Withhold the reply to one detached R submission per round, reconnect,
   reuse the same request ID and show one container start and one correct
   download. A different round needs a different request ID.
4. Record the tested versions, failures, cleanup and hashes. Hold a release
   on unexplained data loss, duplicate execution, false success, unsafe
   cleanup or missing evidence for a proposed supported profile. Make a
   separate decision about publishing a stable tag after reviewing the record.

## Baseline and first contribution

For T1 the five public files matched the retained RC1 distribution and wheel
list. Both rebuilds produced the same ZIP, manifests and inventory. The
875,728-byte ZIP has SHA-256
`e658e7fbed43abbaac25138420a72c901b717adc27f324d40d81f6e2f3b09167`.
A fresh CPython 3.10.12 installation used 30 verified local wheels. All
15 offline checks passed, including 80 tests without skips. This check made
no remote job submissions. The [earlier CIMAT rounds](validation/cimat-2026-12-16.json)
apply to RC1.

To contribute, [compare a local file with its receipt](tasks.md) and report
the revision, platform, commands, expected and observed bytes and SHA-256
in [issue #2](https://github.com/polisplexity/hpc-mcp/issues/2). Label a fresh
run, a simulation or a review of earlier evidence explicitly. Follow the
[contribution guide](../CONTRIBUTING.md) and keep private access details,
data and unreviewed logs out of public reports.
