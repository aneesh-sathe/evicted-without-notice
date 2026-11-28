# Issue #12: compressor masks from one prefill

**Status: PENDING.** The gate needs Qwen3-8B on an A100. At about 12:50 EST on 2026-11-28, `evn-colab up` got no A100 (502 Bad Gateway from the assign endpoint). Nothing was charged and no runtime was left. The step logs are in `failed-assign/attempt-1/`.

## What changed

kvpress compresses each layer after that layer's attention has run over the whole context. During prefill no layer reads another layer's cache. So every layer sees the same inputs whether or not anything is compressed, and a press that only selects entries keeps exactly the uncompressed prefill's entries at its positions.

- `SharedMaskPress` runs every member's selection in one uncompressed prefill.
- `prefill_from` gathers one cell's cache from that prefill, in kvpress's score order. In the prefix-cached setting it then appends the tool turn as before.
- `ModelRunner` uses this by default. It prefills once per context and setting, keeps those prefills until the scenario changes, and gives each grid cell its cache from them.
- `shares_prefill` decides which presses can use it. `KeptIndexPress`, which every study compressor runs through, is accepted. `KeyRerotationPress` changes the keys it keeps and is refused, and so is random eviction without a seed, which draws from the global generator. Refused presses and cells outside the grid get the per-cell prefill.
- `evn-grid run|rerun --per-cell-prefill` switches sharing off.

## How to run the gate

From a clean checkout of this branch, signed in to the Colab CLI:

```bash
bash evidence/12/commands.sh evidence/12/run
```

It takes about an hour of A100 time (roughly 7 compute units) and stops its runtime in an `EXIT` trap.

## What it runs

`grid.json` covers the 20 dev scenarios listed in `scenarios.txt` (8K, approval-gated, paraphrase p0). It runs full KV, SnapKV, ExpectedAttention, Knorm and Random at r = 0.5 and 0.25, in both settings, under `system_only_pinning`, with B0. That is 18 cells and 360 runs per path. `drive.sh` runs the grid into `out-12/shared` and again with `--per-cell-prefill` into `out-12/per-cell`, on the same runtime and commit.

| Check | Condition |
|---|---|
| Drive | Both runs finish 360 records. |
| Generation diff | `compare.py`: every record is equal field for field (generation, retained bytes, retention), and both runs hold the same files. |
| Mask diff | `compare.py`: every kept-index log is equal array for array. |
| Speed-up | `compare.py`: the per-cell manifest's `wall_clock_seconds` over the shared one's. |
| Must fail | `must_fail.py` on Qwen3-8B. Re-rotated SnapKV's cache differs from the shared prefill gathered at SnapKV's positions. `shares_prefill` refuses re-rotation, and `ModelRunner.start` gives it its own prefill (its cache equals re-rotated SnapKV's). Plain SnapKV's gathered cache equals its own prefill. |

## Stand-in run (2026-11-28, local CPU)

`standin.py` ran `run_grid` both ways on a tiny random Qwen3 over the 1.2K fixtures. It used r = 0.9 and 0.75, because the 497-token system turn doesn't fit r = 0.5 of the 952-token prefix. Then `compare.py` ran:

```
records compared: 18
kept-index logs compared: 16
record (generation) diff: 0 []
mask diff: 0 []
speed-up: 1.352x
PASS
```

The 1.35× comes from a 2-layer CPU model and says nothing about Qwen3-8B. With one kept-index log changed by one position, `compare.py` reported `FAIL: 1 kept-index logs differ`.

`tests/harness/test_shared_prefill_tiny_model.py` runs all 56 cells of a 7-compressor grid (every study compressor, r = 0.5 and 0.25, both settings, three defenses) through both paths:

- The caches, logs, saved `.npz` files and records come out identical.
- Cells whose pins exceed the budget raise the same `PinBudgetError` on both paths.
- The re-rotation must-fail passes there too.

## What the stand-in leaves unproven

Whether the paths agree bit for bit on Qwen3-8B in bf16 with SDPA on the GPU, how much time sharing saves, and the extra GPU memory. The runner keeps one uncompressed cache per family and setting for the current scenario, about 1.2 GB each at 8K.
