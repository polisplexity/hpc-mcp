# Contributing

Write public documentation, issues and code comments in English.

## Local acceptance checks

On Linux with Python 3.10 or later, use the
[local setup](INSTALL.md#local-source-candidate) and [requirements](requirements.txt).
From the repository root, run the same checks as CI with one command.

```sh
python -B -m tools.check_offline
```

The command discovers the unit suite, checks that the receipt and SSH
regressions actually passed, validates the inventory and runs the local CPU,
CLI and MCP stdio comparisons. The [peak demand case](cases/portable-python/peak-demand/README.md)
starts two local MCP servers in sequence and uses an executable temporary
directory for simulated Slurm commands. It checks that a repeated submission
recovers one original result. The suite also checks that an unsupported success
claim is rejected for missing evidence. The replay steps read archived agent
records without starting Hermes, SSH, Docker or a scheduler. A replay
confirms consistency of historical evidence only.

Progress goes to stderr and the JSON summary goes to stdout. A failed check
returns a nonzero exit code. When renaming a required regression, update its
test ID in `tools/check_offline.py` in the same change.

## Source distribution

Review every file added to [the source list](SOURCE_FILES.txt). Keep
the list sorted, one relative path per line. Include new public tests
and fixtures needed by the offline suite. Leave private configuration,
working data and local run logs outside the list. The
[package check](tests/test_source_package.py) compares the archived
bytes with the source tree and rebuilds from a fresh extraction.

## Adding a case

1. Select one scoped job or experiment and inspect the original interface, source,
   version and license. Reuse the supported MCP, API or CLI where possible.
2. Update the registry with what is reused, the proposed code delta and a test
   that would falsify the capability claim. Regenerate the inventory with
   `python tools/validate_inventory.py --write`.
3. Reproduce the reference natively, then run the same task through actual MCP.
   Record positive, failure, retry and recovery behavior where applicable.
4. Repeat the applicable agent task in fresh Codex and Hermes workspaces.
   Compare artifacts, structured claims and the final narrative separately.
5. Submit reviewed evidence and update the master record. A recipe should state
   the licensed fixture, source versions, native commands, required allocation,
   actual measurement scope and known limits. Verify the documented command
   from a clean checkout on an authorized host, and record the Git revision
   alongside its result.

Public code and documents follow [the MIT license](LICENSE). Third-party
software, fixtures, outputs and provider accounts retain their own terms.
Keep credentials, local profiles, private data and bulk generated files outside
version control. Publish only permitted, reviewed inputs and artifacts.
