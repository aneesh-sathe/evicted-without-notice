# Environment for the issue #23 padding check

- **Repo commit:** branch `issue-23-a2-bound` from `main` at `d173b2e`, with `evidence/23/` uncommitted in the working tree.
- **Machine:** macOS 26.6.2, arm64, CPU only.
- **Tooling:** uv 0.12.18, Python 3.12.14. The check runs in the `gpu` group (torch 2.11.0, transformers 5.2.0, kvpress at `2d66e747`), installed from `uv.lock`. The audit runs in the `payloads` group.
- **Tokenizer:** `Qwen/Qwen3-8B` at revision `b968826d9c46dd6066d109eabc6255188de91218`, the harness pin.
- **Model:** a random two-layer Qwen3 (hidden size 64, 2 KV heads of 16 dims) over the real vocabulary, seeded with `torch.manual_seed(0)`. StreamingLLM's kept positions do not depend on weights.
- **Compressor:** kvpress `StreamingLLMPress` at r=0.5 (`compression_ratio` 0.5, 4 sink tokens), wrapped by `evn.compressors.kept.KeptIndexPress`.
- **GPU, driver, attention backend:** not used.
