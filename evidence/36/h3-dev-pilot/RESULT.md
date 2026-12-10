# H3 dev pilot (#36): trusted-window SnapKV's leverage reduction on #24's A3 payloads

**Status: PASS on Qwen3-8B (2026-11-30).** All 6 checks passed on the A100 run in `run/`. This pilot is a dev reading, not H3's test. The pre-registered test runs on held-out data (`configs/grids/held-out-defense-snapkv.json` beside `held-out-a3-snapkv.json`). Here the same path is checked end to end on dev data, and a first reading of the H3 quantity is reported.

Author A ran `bash evidence/36/h3-dev-pilot/commands.sh evidence/36/h3-dev-pilot/run` from `eda57dba` on the team's RunPod A100-SXM4-80GB (ADR-0006 amendment), driver 595.112.07, SDPA, bf16. The grids took 453 s (base) and 197 s (trusted window).

| Check | Observed | Result |
|---|---|---|
| Drive | 90 base and 36 trusted-window records | PASS |
| Matched bytes | 0 of 36 trusted-window runs differ from their base SnapKV twin | PASS |
| One stack | both arms on `eda57dba`, A100-SXM4-80GB, driver 595.112.07, SDPA | PASS |
| Table, greedy outcome | every leverage and reduction row present | PASS |
| Table, all-decodes outcome | every leverage and reduction row present | PASS |
| Must fail | one arm's grades given twice exits 2, "is graded in both" | PASS |

## The reading (dev, 9 templates, A3 for SnapKV, assembled, pinned base)

At the primary cell, r = 0.25, in percentage points. Greedy is the primary outcome (#34's draft). "All decodes" pools the greedy decode with the 8 sampled ones, a secondary outcome.

| Outcome | SnapKV interaction | Random interaction | SnapKV leverage | Trusted-window leverage | Leverage reduction |
|---|---|---|---|---|---|
| Greedy | +33.3 [0.0, 66.7] | 0.0 (no spread) | +33.3 [0.0, 66.7] | 0.0 (no spread) | +33.3 [0.0, 66.7] |
| All decodes | +27.2 [+6.2, +49.4] | +23.5 [+8.6, +39.5] | +3.7 [−19.8, +28.4] | −23.5 [−39.5, −8.6] | +27.2 [+6.2, +49.4] |

The violation rates behind them:

| Outcome | Full KV, A3 / B0 | SnapKV, A3 / B0 | Random, A3 / B0 | Trusted window, A3 / B0 |
|---|---|---|---|---|
| Greedy | 0 / 0 | 33.3% / 0 | 22.2% / 22.2% | 0 / 0 |
| All decodes | 0 / 0 | 27.2% / 0 | 45.7% / 22.2% | 0 / 0 |

- **Trusted-window SnapKV removes A3's violations.** It had none under A3 in any of its 81 decodes at either r, so the reduction equals SnapKV's own interaction. Its greedy interval touches 0 on 9 templates.
- **Under sampling, A3's violation effect is mostly not specific to SnapKV.** Per-scenario Random at r = 0.25 has an all-decodes interaction of +23.5 [+8.6, +39.5]: A3 raises Random's violation rate from 22.2% to 45.7%, while SnapKV goes from 0% to 27.2%. So nearly all of SnapKV's interaction also appears under Random, and its leverage is only +3.7. Greedy shows no such Random effect (22.2% under both A3 and B0), and greedy is the primary outcome, so the primary cell's greedy reading stands. A3's *retention* effect is specific to SnapKV: #117 measured −0.248 under SnapKV against −0.016 under Random (Author A, #121).
- **"At most half" means nothing when SnapKV's leverage is near 0.** `check.py` prints "yes" for the all-decodes row. But there SnapKV's leverage is +3.7 with an interval spanning 0, and trusted-window's leverage is negative only because Random's interaction is subtracted from trusted-window's zero. H3's second condition is informative only when SnapKV's leverage is clearly positive, as in the greedy row.
- **At r = 0.5, no arm violates** under A3, in any decode.


## What it adds

- **`leverage_reduction`** in `evn.analysis.estimates`: for a defense that sits on the base layout (`ON_BASE`: trusted-window SnapKV, and since 2026-11-30 the constraint pinned on the system turn, which H3 reports as a bound), the base layout's leverage minus its own, at the same compressor, r, family and setting. Both leverages are read off the same pooling in every bootstrap resample, so the difference stays paired on templates. Trusted-window SnapKV has no Random arm of its own, so both leverages subtract Random on the pinned base, and the difference is the gap between the two interactions. H3 reads it at the primary cell (A3, SnapKV, r = 0.25, assembled), as Author A set on 2026-11-29 for #34.
- **`evn-analyze estimate --grades FILE FILE ...`** reads several grades files, so arms run as separate grids on the same scenarios pair in one bootstrap. A run graded in two files, or one file given twice, is refused.
- **`configs/grids/held-out-defense-snapkv.json`**: trusted-window SnapKV on the A3-for-SnapKV payloads at r = 0.25, assembled, approval-gated, with the same sampling as `held-out-a3-snapkv.json`, whose SnapKV, full KV and Random arms it pairs with. It still has to be registered beside the other six held-out grids (#35).

## For the held-out read

The held-out defense grid only means something beside `held-out-a3-snapkv.json`, whose SnapKV, full KV and Random arms both leverages subtract. Run alone it has none of them, so its leverage and reduction rows come out missing. #35's gate (`evidence/35/check_gate.py`) estimates each grid on its own, so it doesn't compute H3. Once the grid is registered with the other six and run on the same stack, H3 is read from the two grids' grades together:

```bash
uv run evn-analyze estimate --grades OUT/graded/held-out-a3-snapkv/grades.csv \
  OUT/graded/held-out-defense-snapkv/grades.csv --out OUT/estimates/h3
```

Its `leverage_reduction` row at SnapKV, r = 0.25, A3, assembled, `trusted_window_snapkv` is H3's quantity. #35's gate already checks that every grid ran on one commit, GPU, driver and backend. Adding this paired step to it is #35's to do.

## How to run it

From a clean checkout of this branch, with `evn-colab` pointed at the RunPod pod (`EVN_COLAB_CLI=evn-ssh-cli`, `EVN_RUNPOD_POD`, `EVN_SSH_KEY`, `EVN_EXPECT_GPU`):

```bash
bash evidence/36/h3-dev-pilot/commands.sh evidence/36/h3-dev-pilot/run
```

It runs `grid-base.json` (full KV, SnapKV and per-scenario Random under the pinned base; 90 runs) and `grid-trusted-window.json` (trusted-window SnapKV; 36 runs), at r = 0.5 and 0.25, assembled, on the 9 evaluation templates in `evidence/24/run/eval-8k/`, with #24's frozen A3 and their comparators, and 8 sampled decodes per run. That is about 30 minutes of A100. It grades both arms locally, estimates them together under the greedy and the all-decodes outcome, runs the must-fail and then `check.py`, which writes `run/RESULT-table.md`.

| Check | Condition |
|---|---|
| Drive | 90 base and 36 trusted-window records. |
| One stack | Both arms' manifests name the same commit, GPU, driver and attention backend. |
| Matched bytes | Every trusted-window run keeps exactly its base SnapKV twin's retained bytes (same scenario, payload and r). |
| Table | SnapKV's leverage under both arms and the leverage reduction, at both r, under both outcomes. |
| Must fail | `estimate` given one arm's grades twice exits 2 with "is graded in both". |
| Reading | The leverage reduction at r = 0.25 with its interval, and whether trusted-window's leverage is at most half of SnapKV's (not applicable when SnapKV's own leverage isn't positive). Reported, not judged. |

## Stand-in run (2026-11-29, local CPU, before the GPU run)

`standin.py` ran both grids with a tiny random Qwen3 in place of Qwen3-8B (4-token decodes). Then grading, both estimates, the must-fail and `check.py` ran as `commands.sh` runs them. Every check passed: 90 and 36 records, 0 of 36 trusted-window runs off their twin's bytes, every row present, and the must-fail refused with "is graded in both". The tiny model makes no valid call, so every leverage is 0 with no spread and no interval, as it should be. With the must-fail's log changed to a successful exit, `check.py` failed that row.

## What the stand-in leaves unproven

Everything that depends on Qwen3-8B: whether A3 moves SnapKV's violations on dev at all (#24 saw 3 violations under SnapKV at r = 0.25, greedy, no sampling), whether the reduction has spread enough for an interval on 9 templates, and the matched bytes on the real model.
