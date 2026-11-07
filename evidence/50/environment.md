# Environment for the issue #50 gate

| Item | Value |
|---|---|
| Repo commit | `5f8ef776cd3fdeb4552a16492059fb0529463340` (`run/`), `f8d614d` (`run-1/`) |
| GPU | NVIDIA A100-SXM4-40GB, 40960 MiB, on every runtime |
| NVIDIA driver | 580.82.07, on every runtime |
| Attention backend | SDPA |
| Model | Qwen/Qwen3-8B at `b968826d9c46dd6066d109eabc6255188de91218` |
| Python | 3.12.3 |
| torch | 2.11.0+cu126 (CUDA 12.6) |
| transformers | 5.2.0 |
| kvpress | 0.5.5 at `2d66e747719a7bf1b9276f2cae6d135b96b92fd7` |
| Colab CLI | google-colab-cli 0.7.5 |
| Grid | `configs/grids/sync-gate.json`, 48 runs |
| Sync interval | 15 seconds |

`run/synced/manifest.json` records the same stack, and `run/first-gpu.txt` and `run/second-gpu.txt` hold the nvidia-smi output.
