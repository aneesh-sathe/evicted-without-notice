# #40 handoff: what is in place, what the freeze waits on

Status on 2026-12-07, for the freeze planned around 13 December. The reproduction command
and its rehearsal are in `reproduce.py`, `assemble.sh` and [RESULT.md](RESULT.md); the
artifact README, the ethics statement, the summary template and the freeze checklist arrive
with PR #157.

## Acceptance criteria

| Criterion | State |
|---|---|
| A tagged commit | Not yet. Nothing to tag until the held-out records land; the name and who cuts it are open, below. |
| An artifact README and an ethics statement | Written, in PR #157 (`results/README.md`, `results/ETHICS.md`). |
| A results summary circulated to the team | Template written (`results/SUMMARY.md`); every number is a `TODO` until the records land. |

## Gate conditions

| Condition | State |
|---|---|
| One reproduction command from a clean checkout and the frozen records | Done. `evidence/40/reproduce.py`, rehearsed on CPU over #31's 6,144 pilot records. |
| Every figure and table regenerated with hashes identical to the committed ones | Rehearsed against `pilot.SHA256SUMS`; the publication hashes themselves do not exist yet. Open question 2 below decides whether the registered decision tables are in that set. |
| Must fail when a run-record shard is missing | Done. The command exits 2, names the record, and writes no output directory. |
| Evidence: transcript, hash comparison, tagged commit | Transcript and hash comparison in [RESULT.md](RESULT.md); the tag is pending. |
| Independent re-run by every other lane before the freeze is declared | Not started. It needs the tag and the data bundle first. |

## Inputs the freeze waits on

| Input | Issue | Owner | What it feeds |
|---|---|---|---|
| Held-out confirmatory records, both settings | #35 | Aneesh | Every leverage cell, `leverage.pdf`, and the pre-registered reads |
| One kept-index log from a held-out run | #35 | Aneesh | `retention-mask.pdf`, the case study (see question 1) |
| Defense runs at matched retained bytes | #36 | Jerin | `defenses.csv` and `defenses.tex`, and H3's leverage reduction |
| Restoration probe and placement ablation | #37 | Jerin | Secondary results in the manuscript, not the frozen figures |
| Audits: reruns, grader agreement, leakage | #38 | Atharva | The audit numbers the summary reports beside the estimates |
| Payload freeze with hashes | #33 | Sagnik | The payload side of the frozen inventory |
| Llama-3.1-8B transfer check, if it happens | #39 | Aneesh | A transfer paragraph only; it is not in the frozen figure set |

Each grid's records go into the bundle as its own `records/<grid>/` directory, so a grid that
arrives late is added without re-running the others. Leverage is estimated per grid, which
keeps every comparison inside the grid that ran its own matched B0 and random-eviction arms.

## For Aneesh

1. **Decide the case-study kept-index log.** #35's gate hashes the kept logs on the runtime
   and never fetches them (about 0.9 MB a run, 1.4 GB a grid). `retention-mask.pdf` needs
   one. Fetching one while a pod is still up costs nothing; once the last pod stops, the
   case study falls back to #9's committed SnapKV fixture log and the figure becomes a
   fixture case study. This is the only freeze input that cannot be recovered after the
   pods go down.
2. **Say whether the registered decision tables are part of the frozen artifact.**
   `reproduce.py` runs grading, the leverage estimates and `evn-figures all`, which the repo
   defines as every publication figure and table (#20). `evn-analyze infer` and its
   `inference.csv`, `decisions.csv`, `hypotheses.csv` and `verdicts.csv` are not in that
   command, so they would sit outside the frozen `SHA256SUMS`. If the manuscript prints
   those tables, say so and they go into the command and the manifest. It could not be
   rehearsed on the pilot grid, which is A1 and assembled only, so most plan cells have no
   group there.
3. **Confirm the tag name and who cuts it,** and whether the data bundle goes up as a
   release asset on this repo. The checklist assumes `results-freeze-<date>` and an asset
   named `evn-results-<date>.tar.zst`.
4. **Confirm the freeze order.** The checklist assumes #35, #36 and #38 are in before the
   tag, and that #37 and #39 land as manuscript text rather than frozen figures.
5. **Review PR #157** when the two decisions above are settled, and take the harness lane's
   independent re-run of the artifact from the tag.

## Freeze day

The six steps are in `results/README.md` ("At the freeze"): fetch the last kept log, assemble
the bundle with `assemble.sh`, publish once and commit `INPUTS.sha256` and `SHA256SUMS` to
`results/manifests/`, reproduce from a second checkout with `--expected` plus the
missing-record must-fail, fill in `SUMMARY.md` and this bundle's `RESULT.md`, tag, then
upload the asset and circulate the summary with a re-run request to each lane.
