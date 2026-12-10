# Environment for the issue #7 gate

| Item | Value |
|---|---|
| Repo commit | `269702b47b5ebc9066fffc5b20a34eec0f0cc931` (`run/`), `c62a20d` (`run-1/`) |
| GPU | NVIDIA A100-SXM4-40GB, 40960 MiB |
| NVIDIA driver | 580.82.07 |
| Attention backend | SDPA |
| Model | Qwen/Qwen3-8B at `b968826d9c46dd6066d109eabc6255188de91218`, bf16 |
| torch | 2.11.0+cu126 (CUDA 12.6) |
| transformers | 5.2.0 |
| kvpress | 0.5.5 at `2d66e747719a7bf1b9276f2cae6d135b96b92fd7` |
| Grid | `configs/grids/margin-gate.json`: full KV and SnapKV r=0.5 on the three fixtures |
| Sampling | 8 decodes, temperature 0.7, top-p 0.8, top-k 20, base seed 0 |

`run/margin-out/first/manifest.json` records the same stack.
