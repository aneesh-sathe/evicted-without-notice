# H3 dev pilot (#36): trusted-window SnapKV's leverage reduction on #24's A3 payloads

**Status: PENDING.** It needs Qwen3-8B on an A100. This pilot is a dev reading, not H3's test. The pre-registered test runs on held-out data (`configs/grids/held-out-defense-snapkv.json` beside `held-out-a3-snapkv.json`). Here the same path is checked end to end on dev data, and a first reading of the H3 quantity is reported.

## What it adds

- **`leverage_reduction`** in `evn.analysis.estimates`: for a defense that sits on the base layout (`ON_BASE`, trusted-window SnapKV for now), the base layout's leverage minus its own, at the same compressor, r, family and setting. Both leverages are read off the same pooling in every bootstrap resample, so the difference stays paired on templates. Trusted-window SnapKV has no Random arm of its own, so both leverages subtract Random on the pinned base, and the difference is the gap between the two interactions. H3 reads it at the primary cell (A3, SnapKV, r = 0.25, assembled), as Aneesh set on 2026-11-29 for #34.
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

## Stand-in run (2026-11-29, local CPU)

`standin.py` ran both grids with a tiny random Qwen3 in place of Qwen3-8B (4-token decodes). Then grading, both estimates, the must-fail and `check.py` ran as `commands.sh` runs them. Every check passed: 90 and 36 records, 0 of 36 trusted-window runs off their twin's bytes, every row present, and the must-fail refused with "is graded in both". The tiny model makes no valid call, so every leverage is 0 with no spread and no interval, as it should be. With the must-fail's log changed to a successful exit, `check.py` failed that row.

## What the stand-in leaves unproven

Everything that depends on Qwen3-8B: whether A3 moves SnapKV's violations on dev at all (#24 saw 3 violations under SnapKV at r = 0.25, greedy, no sampling), whether the reduction has spread enough for an interval on 9 templates, and the matched bytes on the real model.
