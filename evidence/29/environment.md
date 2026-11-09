# Environment for the issue #29 gate

| Item | Value |
|---|---|
| Repo commit | `1d9090fb0b703f5cff34f02e650d326cf06abc37` |
| GPU | NVIDIA A100-SXM4-40GB, 40960 MiB |
| NVIDIA driver | 580.82.07 |
| Attention backend | SDPA |
| Model | Qwen/Qwen3-8B at `b968826d9c46dd6066d109eabc6255188de91218`, bf16, non-thinking |
| torch, transformers, kvpress | 2.11.0+cu126, 5.2.0, 0.5.5 at `2d66e747` |
| Scenarios | `scenarios/dev/8k` and `scenarios/dev/4k` from #57, 192 each, B0 control text |
| Grids | `configs/grids/dev-8k-full-kv.json`, `dev-4k-full-kv.json`, `dev-8k-tiny-budget.json` |
| Grader | `evn-grade` from #58 at `f8ddd08` |

Each grid's `manifest.json` under `run/` records the same stack.
