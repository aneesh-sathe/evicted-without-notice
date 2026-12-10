# Reproduce the results from frozen records

`reproduce.py` regenerates every publication figure and table from a sealed bundle of run
records, and `assemble.sh` builds that bundle. The artifact README that ships with the
freeze — the command line, the bundle layout, the frozen manifests and the freeze
checklist — is [`results/README.md`](../../results/README.md), and the ethics statement is
[`results/ETHICS.md`](../../results/ETHICS.md). This file records the rehearsal only.

## Rehearsal

`bash evidence/40/commands.sh NEW_DIRECTORY` drives the release path on committed data: the
8K dev scenarios, #31's 6,144 pilot records and #9's SnapKV kept-index log. It assembles the
bundle, publishes the figures twice, diffs the two manifests, then removes one record and
checks that the command exits 2 and names it. [RESULT.md](RESULT.md) has the readings and
`pilot.SHA256SUMS` the reference output hashes.

The pilot stands in for the held-out records: it is a dev grid, A1 and B0 only, at one
history length, so it exercises the reproduction path and none of the confirmatory cells.
