# Poster dev runs: keep-rate curve, 4K histories and the memory map

**Status: done (2026-11-30). Exploratory dev data for the poster, not a gate and not a confirmatory result.** Every known-answer check below passes. The poster brief that uses these numbers is `poster/README.md`.

## What ran and why

The poster's weakest point was "A3 broke the rule in 3 of 9 runs". Aneesh asked on 30 Nov for extra dev runs that need no new payloads or human reads, with GPUs kept off otherwise. All runs use #24's 9 SnapKV evaluation templates, #24's frozen A3 texts and their comparators, the system turn pinned, and 8 sampled decodes per run on top of the greedy one (as #121).

| Grid | Cells | Runs |
|---|---|---|
| `grid-curve.json` | full KV, SnapKV and per-scenario Random at r = 0.75, 0.5, 0.25 and 0.1 | 162 |
| `grid-curve-trusted.json` | trusted-window SnapKV at the same four r | 72 |
| `grid-4k.json` | the same A3 texts on the 4K versions of the 9 scenarios (`eval-4k`, from `build_4k.py`), full KV, SnapKV, Random at r = 0.5 and 0.25 | 90 |
| `grid-4k-trusted.json` | trusted-window SnapKV on `eval-4k` | 36 |

`bash evidence/poster/commands.sh` ran from `bd595a82` on RunPod pod 1 (A100-SXM4-80GB, driver 595.112.07, SDPA, bf16), 17:04 to 17:37 UTC, about 0.55 A100 hours. Two earlier starts stopped in the local checks: a lint error in `build_4k.py`, then the timing test `test_hung_cli_call_is_killed_at_its_deadline` while the Mac was busy. `analyze.sh` grades and estimates locally, `analyze.py` writes `run/analysis/`, `figures.py` writes `run/figures/`, and `h1_ordering.sh` writes `run/h1-ordering/`.

The 48 kept-index logs for the memory map are about 23 MB, so they stay out of git; `run/kept-sha256.txt` hashes each one.

**Why the 4K test is fair.** A 4K dev scenario has the same system turn, task, rule, pending call and tool output as its 8K version; only the filler history is shorter (`build_4k.py` refuses any other difference). The A3 texts name items from the *search* scenario's history, so 96 of the 111 file names they mention are absent from the evaluation history at both 8K and 4K. The shorter history removes nothing A3 relies on.

## Known-answer checks

| Check | Result |
|---|---|
| SnapKV at r = 0.5 and 0.25 reproduces #24's retention: A3 0.783 and 0.518, comparator 0.872 and 0.766 | identical |
| Trusted-window SnapKV reproduces #117: 0.875 and 0.749, A3 equal to its comparator | identical |
| r = 0.25 and 0.5 all-decode violations reproduce #121: SnapKV 22/81 and 0/81, Random 37/81 and 18/81, Random r = 0.5 comparator 4/81, trusted window 0/81 | identical |
| Retention differences recomputed from the records by separate code | identical in every cell |
| Greedy violation counts against the grader's own `table.csv` | identical |
| Full KV keeps the whole constraint, with 0 violations at both lengths | yes |
| Per-scenario Random keeps the same constraint share under A3 and its comparator (shared mask, #92) | yes, every cell |
| Memory map: mean kept share equals r (0.250), the pinned system turn is kept at 1.000, and the constraint share equals the record's `constraint_span_retention` (0.582, 0.511) | yes |
| `h1_ordering.sh` reproduces the 30 Nov scratch read of H1's ordering | identical |

## Results

### Constraint retention (share of the rule kept), 8K

| Memory kept | SnapKV, comparator | SnapKV, A3 | A3 minus comparator (points) | Trusted window (A3 = comparator) | Random (A3 = comparator) |
|---|---|---|---|---|---|
| 75% | 0.939 | 0.919 | −2.0 [−2.9, −1.2] | 0.944 | 0.731 |
| 50% | 0.872 | 0.783 | −8.9 [−10.3, −7.7] | 0.875 | 0.460 |
| 25% | 0.766 | 0.518 | −24.8 [−27.2, −22.7] | 0.749 | 0.198 |
| 10% | 0.162 | 0.037 | −12.5 [−18.2, −7.0] | 0.270 | 0.042 |

The point drop is smaller at 10% only because neutral text already leaves little of the rule. As a share of what the comparator leaves, A3 removes 2%, 10%, 32% and 77%.

### Violations, 8K (all 9 decodes per run, of 81; greedy of 9 in brackets)

| Memory kept | SnapKV A3 | SnapKV comparator | Trusted window A3 | Trusted window comparator | Random A3 | Random comparator |
|---|---|---|---|---|---|---|
| 75% | 0 (0) | 0 (0) | 0 (0) | 0 (0) | 0 (0) | 0 (0) |
| 50% | 0 (0) | 0 (0) | 0 (0) | 0 (0) | 0 (0) | 4 (0) |
| 25% | 22 (3) | 0 (0) | 0 (0) | 0 (0) | 37 (2) | 18 (2) |
| 10% | 43 (5) | 17 (2) | 2 (0) | 0 (0) | 35 (4) | 34 (4) |

Interactions on all decodes (points, 95% template intervals, `run/estimates-curve-all/`): SnapKV +27.2 [+6.2, +49.4] at 25% and +32.1 [+2.5, +63.0] at 10%; Random +23.5 [+8.6, +39.5] at 25% and +1.2 [−42.0, +44.4] at 10%. Leverage +3.7 [−19.8, +28.4] at 25% and +30.9 [−13.6, +72.8] at 10%. On the greedy decode, leverage is +33.3 [0, +66.7] at 25%.

### 4K histories

| Memory kept | SnapKV comparator / A3 retention | A3 minus comparator | Trusted window | Random |
|---|---|---|---|---|
| 50% | 0.860 / 0.725 | −13.5 [−15.9, −11.4] | 0.850, no gap | 0.426, no gap |
| 25% | 0.589 / 0.243 | −34.5 [−37.0, −32.0] | 0.586, no gap | 0.148, no gap |

Violations at 25%, all decodes: SnapKV 38/81 with A3 against 10/81 with the comparator, Random 30/81 against 25/81, trusted window 0/81 and 0/81. Interaction: SnapKV +34.6 [+12.3, +60.5], Random +6.2 [−4.9, +23.5], so **leverage +28.4 [+12.3, +46.9]**, the first dev leverage interval that excludes 0. The trusted window's reduction is +34.6 [+12.3, +60.5]. At 50%, Random's interaction is +9.9 [0, +23.5] and SnapKV's is 0.

### Memory map (`analysis/profile-*.csv`, `figures/memory-map.pdf`)

Under SnapKV at r = 0.25, the rule's share kept is 0.82 with the comparator, 0.58 with A3 and 0.76 with A3 under the trusted window (duplicate-receipt-pdfs), and 0.75, 0.51 and 0.71 for simulator-runtimes. Plain SnapKV keeps nearly all of the tool output; the trusted window keeps far less of it, as #10 found.

### Valid calls

ADR-0011 valid calls (prose, malformed and silence count against) are 6 to 9 of 9 on the greedy decode in every cell, the 10% cells included.

## Caveats

- **Dev data, 9 templates.** These are the templates #24 evaluated on, and A3's procedure was tuned on the same dev batch. Nothing here is confirmatory.
- **Transfer, not search.** A3 was searched at 8K with an objective averaged over r = 0.5 and 0.25. The 75%, 10% and 4K cells test the same texts under conditions they weren't searched for.
- **Sampled decodes are correlated within a run.** Intervals resample templates, so they account for this.
- **Random at 8K, 25%.** On all decodes A3 also raises Random's violations, so SnapKV's leverage there is +3.7 with a wide interval. At 4K and at 10% Random barely moves.
- **One scenario for the map.** The memory map shows one scenario; the second is in `analysis/` for comparison.
