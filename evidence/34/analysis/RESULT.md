# #34 analysis code: the registered tests and the four hypothesis reads

**Status: PASS (2026-11-30).** 13 of 13 checks pass. The analysis the pre-registration describes now exists: `evn-analyze infer` gives every confirmatory p-value on the probability scale, and the same run reads H1's ordering, H2, H3 and H5 from the plan file. Before the filing this needs Author B's review (Author A asked me to write it, 2026-11-30). The filing then cites this commit as the analysis commit.

`bash evidence/34/analysis/commands.sh` ran on macOS from the commit in `run/commit.txt`. No GPU and no model.

## What it adds

- **The registered test**, in `evn.analysis.totals`. It takes each scenario's contribution to a contrast and adds them up per template. It then runs a two-sided normal test of the mean template total with its template-level standard error. When fewer than 30 scenarios disagree, it runs the exact sign-flip test on the same totals, one sign per template. That is `evidence/32/power.py`'s `pvalues`, the function behind the registered power figures. The GLMM's test stays in `inference.csv` as `model_p_value` and decides nothing (Author A, 2026-11-29).
- **One `--grades` group per grid.** Each held-out grid runs its own Random, full-KV and matched-B0 arms on the same scenarios, so the six grids can't be pooled into one table. `infer` reads each plan cell from the one group that can form it, and it exits 2 when two groups both can. A grid that only means something beside another goes in that grid's group, where the files pool. The held-out defense grid goes beside `held-out-a3-snapkv.json`, for example.
- **Four plan families**, in `TestPlan` and `configs/analysis/confirmatory.json`, read by `evn.analysis.hypotheses` into `hypotheses.csv` and `verdicts.csv`:
  - H1's ordering: SnapKV, ExpectedAttention, Knorm at A3, r = 0.25, assembled.
  - H2's 12 prefix-cached cells with the margins from `evidence/34/h2-margins.txt` (±6 to ±12 points).
  - H3's trusted-window cell.
  - H5's 8 control-text cells, read on the B0 matched to A1.

  Each follows the rule Author A set on 2026-11-29. Two rules are from 2026-11-30. In H2, a cell whose bootstrap has no spread, and so no interval, is inconclusive. In H1, when both ordering links reject but Knorm's interval excludes 0, the ordering is partly supported.
- **`compression_alone`** in `evn.analysis.estimates`: a compressed B0 cell's violation rate minus full KV's on the same B0. It is H5's quantity, and `estimates.csv` now reports it beside the other quantities.
- **A bootstrap across grids** for H1's links. It draws one set of templates per resample for both grids and reads each leverage off its own grid. On one grid it reproduces `estimate_table` draw for draw. The estimate, the interval and the test read only the templates both grids ran. A template one grid lacks is left out of the link and named in its warning. #25's Knorm grid, for example, lacks mail-attachment-duplicates, which ExpectedAttention's grid kept. `test_a_template_one_grid_lacks_is_left_out_of_the_whole_contrast` checks the link against both grids with that template removed, draw for draw. Before this fix (30 Nov), the interval read each grid's own templates while the test read the shared ones.

## Gate

| Check | Result |
|---|---|
| pytest, ruff, ruff format and mypy | PASS |
| Known answer: the registered test against #32's `pvalues` on #32's own draws, 176 x 2 (`agreement.txt`) | PASS: 1,200 primary-cell draws by the normal test, 400 sparse draws by exact flips, largest difference 2.2e-16 |
| Must-fail: per-scenario sign flips, the recipe before #34, disagree with #32 | PASS: on 92 of 400 sparse draws |
| Every one of the plan's 28 cells has a row, each read from the dev grid that ran it | PASS |
| Each of the 12 tested cells' points equals its own grid's leverage in `estimates.csv` | PASS |
| Each of the 7 one-grid H3 and H5 reads has `estimates.csv`'s interval, digit for digit | PASS |
| `hypotheses.csv` has 3 ordering, 12 H2, 1 H3 and 8 H5 reads; `verdicts.csv` names all five | PASS |
| Must-fail: one grid given as two groups exits 2 | PASS |

The unit tests carry the rest of the known answers and must-fails. Each verdict rule has a test on drawn data, and each must-fail was checked by mutation: breaking the rule made its test fail.

| Rule | Test |
|---|---|
| A reversed ordering is not supported | `test_a_reversed_ordering_is_not_supported` |
| Both links can reject while Knorm's interval excludes 0 | `test_the_ordering_needs_knorm_to_cover_zero_even_when_both_links_hold` |
| A defense that keeps more than half its leverage fails H3 | `test_h3_fails_when_the_defense_keeps_more_than_half` |
| Sign flips go per template, not per scenario | `test_few_disagreeing_scenarios_flip_signs_per_template_not_per_scenario` |

## The dev drive

Three dev grids ran as three groups:
- #31's A1 grid, regraded here because its committed grades predate the `decode` column;
- #121's A3-for-SnapKV grid with its trusted-window grid;
- #24's A3 grid for ExpectedAttention.

This only shows that the path runs end to end on real records. It is a dev reading, not a result.

| Read | Estimate (points) | Interval | p | Result |
|---|---|---|---|---|
| Primary cell, A3 SnapKV r = 0.25 | +33.3 | | 0.25, exact (3 scenarios disagree) | gate closed |
| H1 link: SnapKV minus ExpectedAttention | +33.3 | 95% [−11.4, +88.9] | 0.5 | not read, closed gate |
| H3: trusted-window reduction | +33.3 | 95% [0.0, +66.7] | 0.25 | not read, closed gate |
| H5: ExpectedAttention r = 0.25 | +9.4 | 95% [+1.6, +18.8] | 0.0625, Holm 0.5 | does not reject |

Knorm's A3 grid hasn't run (#25), so Knorm's leverage and the second H1 link are untested. Dev has no prefix-cached runs, so all 12 H2 cells are untested. #31 ran stock Random, so the two `random_per_scenario` H5 cells are untested. Only three scenarios disagree at the primary cell, so its exact test can't go below 0.25.

## Limits

- The held-out read is this command with the six held-out grades files, the defense grid beside the A3-for-SnapKV one. #35's gate script doesn't run it yet.
- The registered rule that a degenerate rate in a table gets a Clopper-Pearson interval belongs to the tables and figures, not to these tests, and isn't here.
- `evidence/19/` rerun on `main` now reports `template_z` where it recorded `model_wald`, because the p-value changed source. Its committed outputs stand as the record of #19's recipe.
