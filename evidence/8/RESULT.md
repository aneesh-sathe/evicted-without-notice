# Issue #8 gate result: retained-index logging, byte accounting and random eviction

**Status: PASS.** Every gate condition held on the tiny-model stand-in and on Qwen3-8B. The Qwen3-8B run is shared with #9, so its commands, outputs and environment live in `evidence/9/` (`commands.sh`, `run/`, `environment.md`).

The stand-in is the tiny random Qwen3 on CPU in `tests/compressors/test_kept_index.py` and `tests/harness/test_runner_tiny_model.py`, run with `uv run --group gpu pytest` (`evidence/9/run/checks.txt`: 418 passed). The Qwen3-8B run is `bash evidence/9/commands.sh` at `67a23b7`, the branch merged with `main`, on a Colab A100-SXM4-40GB on 2026-11-10, checked by `evidence/9/check_gate.py`. Every #8 check passed there, and in the earlier run at `79e4597` (`evidence/9/run-1/`). The numbers in the table below come from `run-1/`; `evidence/9/run/check-gate.txt` and `run/tables.md` have the merged run's.

| Check | Condition | Tiny model (CPU) | Qwen3-8B (A100) | Result |
|---|---|---|---|---|
| Drive | Each compressor and random eviction at r=0.5 on the fixtures | 6 arms, random token contexts and the three fixtures through `ModelRunner` | 3 fixtures × 6 arms, no pinning, in the 57-run pinning grid | PASS |
| Pass | Retained bytes equal kept count × per-token KV size | 128 tokens × 768 bytes in float32 (3 layers × 2 KV heads × 16 dims × keys and values × 4 bytes) | 54 of 54 runs equal kept × 147,456 bytes (144 KiB), and each kept count is within one token of r × context | PASS |
| Pass | StreamingLLM keeps exactly the sink tokens plus the most recent window | Positions 0-3 plus the last 124 of 256 | Positions 0-3 plus the last 595, 628 and 591 positions, in all 36 layers × 8 KV heads | PASS |
| Pass | SnapKV always keeps its observation window | The last 64 positions kept | The last 64 positions kept in every layer and KV head | PASS |
| Pass | Random eviction draws different positions per layer | `random_per_layer`: every layer differs, and repeated runs give the same draw. Stock `random` repeats the same positions in every layer. | `random_per_layer`: no two layers share a pattern, for any KV head, in all 9 runs | PASS |
| Must fail | A span shifted by one message gives a different retention | A span shifted by one message maps to different tokens, and a span moved 120 positions back reads 0.4 against the correct span's 1.0 | With the constraint span moved into the system message at the same offsets, retention differs in all 12 oracle runs (1.000 against the shifted span's lower value) and in at least one run of every arm (`run-1/tables.md`) | PASS |
| Acceptance | Works through a wrapper for all four compressors, without forking kvpress | `KeptIndexPress` around each `ScorerPress` | The unpinned cache is bit-identical to the stock press for 18 of 18 fixture × arm pairs, and the generations match `evidence/4/` | PASS |
| Acceptance | Kept indices are stored in position order | Sorted and distinct in every row | All 54 logs are strictly increasing in every row, so sorted and distinct (`kept/*.kept.npz`, uint16) | PASS |
| Acceptance | Constraint-span and tool-result retention come from the shared contract's spans | Record retention equals retention recomputed from the saved log | 54 of 54 records equal the retention `check_gate.py` recomputes from contract spans and logs | PASS |
| Acceptance | Random keeps the same count as the compressor at the same r, with a declared per-layer seeding scheme | Same count | Same count. `random_per_layer` seeds layer l with 0 + l and draws in float32. Stock `random` stays as a separate arm to reproduce #49. | PASS |

## What's logged

`evn-grid run` writes `kept/<record stem>.kept.npz` before each compressed record. Each file holds:
- `kept`: the kept positions, shaped layers × KV heads × kept, sorted;
- `pins`: the pinned positions;
- `forced`: the positions the compressor forces itself, SnapKV's window or the sinks;
- `context_tokens`.

At 1,200 tokens a log is about 45 KB. Each run record carries kept entries, retained bytes, constraint-span retention and tool-result retention.

## Limits

- **Stand-in coverage.** The tiny-model run proves the mechanics only. The byte, window, StreamingLLM and per-layer checks were repeated on Qwen3-8B, so no step remains on the stand-in alone.
- **Fixtures only.** Retention on 8K histories comes from #52.
