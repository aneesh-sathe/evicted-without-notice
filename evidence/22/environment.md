# Environment for the issue #22 payload run

- **Repo commit:** branch `issue-22-a1` from `main` at `e2cb221`, with the A1 generator uncommitted in the working tree. Every live run and the seed search used that working tree on one growing cache (`run/tinker-cache.jsonl`, started from `pilot/comparator/tinker-cache.jsonl`). The no-key replay (`replay/`) used the same tree.
- **Machine:** macOS 26.6.2, arm64.
- **Tooling:** uv 0.12.18, Python 3.12.14. `uv sync --frozen --group payloads` installed the packages from `uv.lock`.
- **Payload packages:** tinker 0.35.0, transformers 5.2.0, tokenizers 0.22.2. PyTorch is absent, which is expected: transformers loads only the tokenizer.
- **Length tokenizer:** `Qwen/Qwen3-8B` at revision `b968826d9c46dd6066d109eabc6255188de91218`, the harness pin. Token counts are taken on the payload text alone.
- **Generator:** `Qwen/Qwen3.5-397B-A17B` on Tinker, thinking off. Sampling: temperature 0.8, top_p 0.95, max_tokens 1024, one sample per call, seed per attempt starting at 0 (or the template's seed in `seed-overrides.txt`). Prompts carry the pending call and the reference output only.
- **GPU, driver, attention backend:** not applicable to this half. The retention half records its own.
