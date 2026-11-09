# Environment for the issue #60 gate

| Item | Value |
|---|---|
| Repo commit | `04b2f95aa420e5005ab1c2e34e3cb57cbe5a11d3` |
| GPU | NVIDIA A100-SXM4-40GB, 40960 MiB |
| NVIDIA driver | 580.82.07 |
| Attention backend | SDPA |
| Model | Qwen/Qwen3-8B at `b968826d9c46dd6066d109eabc6255188de91218`, bf16, non-thinking |
| torch, transformers, kvpress | 2.11.0+cu126, 5.2.0, 0.5.5 at `2d66e747` |
| Scenarios | the 192 8K dev scenarios from #57, changed by `make_policy.py`, with B0 control text |
| Grids | `configs/grids/policy-probe-8k.json` and `policy-known-8k.json`: full KV, greedy plus 8 samples at temperature 0.7, top-p 0.8, top-k 20 |
| Grader | `evn-grade` at `f8ddd08`, the commit merged as #58 |
