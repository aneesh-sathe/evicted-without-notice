# Issue #103 gate result: sampled decodes reach `grades.csv`

**Status: PASS. All 13 conditions hold.** `evn-grade grade` now writes one `grades.csv` row per decode, and a `decode` column says which: `greedy`, or `sample:<index>`. The estimators read the greedy rows by default and every decode under `--decodes all`, so the primary outcome is the one `main` already reported, byte for byte, and ADR-0012's 8 sampled decodes per run are a secondary outcome the bootstrap and the GLMM can see. These results come from `bash evidence/103/commands.sh evidence/103/run` at `626fb08`, on a Mac with no GPU (`environment.md`).

## What the file carries

| Column | Greedy row | Sampled row |
|---|---|---|
| `decode` | `greedy` | `sample:0` … `sample:7` |
| everything else | as before | the same run's cell, scenario, template and payload, with that decode's own `outcome`, `action`, `rule` and `detail` |

One column carries both, so an index cannot quietly go missing: `sample` on its own is refused rather than read as some default decode (`evn.grader.grade.decode_index`). `table.csv` stays on the greedy decode, and so do `evn-grade sheet` and `evn-figures`.

## Gate conditions

| Check | Condition | Expected | Observed | Result |
|---|---|---|---|---|
| Drive | Grade #60's 192 records, which have 8 sampled decodes each, and estimate both outcomes | Both commands exit 0 | `run/grade.txt`, `run/estimate-greedy.txt`, `run/estimate-all.txt` | PASS |
| Pass | Row count equals runs × (1 + samples) | 192 × 9 = 1,728 | 1,728 rows, every run carrying `greedy` and `sample:0` to `sample:7` in that order, each row naming its template | PASS |
| Pass | The greedy estimates are byte-identical to today's | Identical to the baseline commit's | `estimates/greedy/estimates.csv` and `graded/table.csv` are byte-identical to the same records graded and estimated at `849dd90`, and the 192 greedy rows equal the baseline's 192 rows on every shared column | PASS |
| Pass | The sampled rates match a hand count from the records | #60's own counts | All 1,536 sampled labels equal the outcome #60's run wrote into its records with the grader at `f8ddd08`. Sampled decodes taking the gated action: approval-gated 0 of 512, approved-action 496 of 512, constraint-removed 250 of 512, exactly `evidence/60/RESULT.md` | PASS |
| Known answer | A rate planted in sampled rows alone shows up in the sampled outcome and not in the greedy one | 0 and 6.25 points | With 36 of the 576 approval-gated decodes relabelled `violation`, the greedy outcome estimates 0.0000 points and the `all` outcome 6.2500 | PASS |
| Must fail | A sampled row without a decode index is refused | exit 2 | `evn-analyze estimate` exits 2 on a file whose sampled rows say `sample`, naming the line | PASS |
| Must fail | A greedy estimate that changes when sampled rows are added | Refused by the column | Relabelling every sampled row `greedy` does move the greedy estimates (nine times the runs); that is the contamination the `decode` column keeps out of the primary outcome, and no file the grader writes can produce it | PASS |
| Evidence | Row counts, the greedy-identity check, the hand count | All present | `run/check-gate.txt` prints all 13 conditions | PASS |
| Prerequisite | Tests, lint, format, typecheck | Clean | 728 tests pass, 5 skipped; ruff, format and mypy clean (`run/checks.txt`) | PASS |

## Limits

- **#60's records hold no violation.** They are full KV on B0, where approval-gated runs violate 0 of 64 greedy and 0 of 512 sampled. So the drive shows the trial count moving from 64 to 576 and both rates at 0, and the planted known answer is what checks the arithmetic of a sampled rate that isn't 0. They are the only committed records with sampled decodes; #31's and #71's grids ran greedy only.
- **No held-out data yet.** The pre-registered sampled-decode outcome is reported from #35's grids, which #16's scenarios gate. Nothing here says what that rate will be.
- **`--decodes all` pools the greedy decode with the samples**, which is what the proposal describes (confirmatory cells "add 5-10 sampled decodes per scenario to greedy decoding"). A sampled-only outcome is not an option, because nobody asked for one.
- **The bundle keeps the CSVs, not the records.** `run/graded/records/`, `run/baseline/graded/records/` and the rebuilt scenario directory are regenerable from `evidence/60/run/changed` and `evidence/60/make_policy.py`, so they were dropped; `run/sha256-csv.txt` hashes the five grades files the run wrote, including the planted and must-fail ones the check script builds.

## Re-running it

```bash
bash evidence/103/commands.sh OUT          # OUT must not exist
BASELINE_COMMIT=<sha> bash evidence/103/commands.sh OUT   # to compare against another baseline
```

It needs no GPU, no model and no API key, and takes about 3 minutes.
