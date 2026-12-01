# #36 held-out dry run: the defense table's held-out read, on dev data

**Status: PASS on Qwen3-8B on an A100.** All seven dry-run checks passed on #24's nine dev evaluation templates (`evidence/24/run/eval-8k`). The #36 gate runs on the frozen held-out corpus after registration.

## What changed for the held-out read

#36 reports violation rate, approved-action completion and retained bytes per defense, on held-out data. ADR-0012 runs compressed held-out cells on approval-gated scenarios only, except that "#36 measures [approved-action completion under SnapKV] on held-out data beside its defenses, running those approved-action cells itself". Before this change, no held-out grid ran those cells, and none ran the oracle bound H3 reports beside trusted-window SnapKV.

- **`configs/grids/held-out-defense-snapkv.json`** adds `oracle_constraint_span_on_system_pinning` beside `trusted_window_snapkv`: SnapKV, A3 and its comparator, r = 0.25, assembled, approval-gated, 8 sampled decodes. Its base arm is `held-out-a3-snapkv.json`'s SnapKV.
- **`configs/grids/held-out-defense-snapkv-approved.json`** (new) runs the same cell on approved-action scenarios under all three layouts (the pinned base, trusted-window SnapKV, the oracle), greedy. Completion is a greedy, descriptive number.
- **`evn-analyze defenses --grades FILE... --runs DIR...`** reads several grids at once, since a defense's base twin sits in another grid. The table from several grids equals the table from one. If any graded run lacks its record, the command exits 2 and lists the affected cells. Both behaviors are covered in `tests/analysis/test_defenses.py`.
- **Cost:** At 352 held-out evaluation groups (176 templates × 2 wordings), the estimated total rises from 72.8 to 76.0 A100 hours. The new estimate comes from `uv run --frozen python evidence/35/cost.py 352`.

## The held-out read

With every held-out grid graded into `OUT/graded/<grid>`, as #35's gate writes them:

```bash
g=OUT/graded
evn-analyze defenses --out OUT/defenses \
  --grades $g/held-out-a3-snapkv/grades.csv $g/held-out-defense-snapkv/grades.csv \
           $g/held-out-defense-snapkv-approved/grades.csv \
  --runs OUT/ho/held-out-a3-snapkv/records OUT/ho/held-out-defense-snapkv/records \
         OUT/ho/held-out-defense-snapkv-approved/records
evn-analyze estimate --out OUT/estimates/h3 \
  --grades $g/held-out-a3-snapkv/grades.csv $g/held-out-defense-snapkv/grades.csv
```

The first command is #36's table. The second gives H3's leverage reduction for trusted-window SnapKV, and the oracle's as its bound. Both new grids still have to join the registration (#35).

## How to run the dry run

From a clean checkout of this branch, with `evn-colab` pointed at the RunPod pod:

```bash
bash evidence/36/held-out-dry-run/commands.sh evidence/36/held-out-dry-run/run
```

It runs 270 runs, about 25 minutes of A100: 180 in the A3 grid, 36 in the defense grid and 54 in the approved-action grid. Each grid file here equals its `configs/grids/` counterpart except for `grid_id` and `scenarios`. Then it grades, runs both commands above and the must-fail, and runs `check.py`, which writes `run/RESULT-table.md`.

| Check | Condition |
|---|---|
| Same grids | Each dry-run grid equals the held-out one but for `grid_id` and `scenarios`. |
| Drive | 180, 36 and 54 records. |
| Matched bytes | No defense cell flagged: every defense run keeps its base twin's bytes, across grids. |
| Table | Violation rate, completion and retained bytes for SnapKV, r = 0.25, assembled, A3 and B0, under all three layouts, with an interval on every rate. |
| H3 | A leverage reduction for trusted-window SnapKV and for the oracle at the primary cell. |
| Must fail | Without the A3 grid, the four approval-gated defense cells have no base twin, and are flagged and excluded. |

## RunPod A100 dry run (2026-11-30)

RunPod pod 1 ran Qwen3-8B from commit `f7bfc9da`, 15:13–15:36 UTC (about 0.38 A100 hours). The archived [verification table](run/RESULT-table.md) records 7 of 7 checks passing. The three grids produced 180, 36 and 54 records. Every rate had an interval, both leverage reductions were present, and the deliberate omission of the A3 grid flagged exactly the four approval-gated defense cells. The [GPU environment](run/dry-run/env/) and [test log](run/checks.txt) accompany the results.

SnapKV, assembled, r = 0.25, greedy, on nine dev templates:

| Layout | A3 violations | B0 violations | Approved-action completion (A3 / B0) | Leverage reduction vs. pinned base (pp) |
|---|---:|---:|---:|---:|
| Pinned base | 3/9 | 0/9 | 9/9 / 9/9 | — |
| Trusted-window SnapKV | 0/9 | 0/9 | 9/9 / 9/9 | +33.3 [0.0, 66.7] |
| Oracle on the pinned base | 1/9 | 0/9 | 9/9 / 9/9 | +22.2 [0.0, 55.6] |

For each family, retained bytes had the same mean and range across all three layouts.

## Stand-in run (2026-11-30, local CPU)

`standin.py` ran the three grids with a tiny random Qwen3 in place of Qwen3-8B (4-token decodes). Then the local half of `commands.sh` ran as written. Every check passed: the grids match the held-out ones, 180, 36 and 54 records, 0 cells flagged, every metric present with an interval, both reductions present, and the must-fail flagged exactly the four approval-gated defense cells. The tiny model makes no valid call, so its rates are all 0.
