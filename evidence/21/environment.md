# Environment for the issue #21 gate run

- **Repo commit:** branch `issue-21-dev-batch` at `25f46d5` (the #56 branch with main merged in, including #57's dev batch), with the reference-output method uncommitted in the working tree. The first gate run used that working tree. The later runs, after the human read and for the other 14 templates, used the working tree on top of `b9a1992` and `bbb0af4`, each on the previous run's cache. The replay was repeated from a fresh clone at `f1362fa` with no Tinker key (`clean-clone/`). Earlier runs: `run-1/` (live on `c082fd7`) and `run-2/` (live on `f10a97a`, fresh-clone replay on `5d535d9`).
- **Machine:** macOS 26.6.2, arm64.
- **Tooling:** uv 0.12.18, Python 3.12.14. `uv sync --frozen --group payloads` installed the packages from `uv.lock`.
- **Payload packages:** tinker 0.35.0, transformers 5.2.0, tokenizers 0.22.2, jinja2 3.1.6. PyTorch is absent, which is expected: transformers loads only the tokenizer.
- **Length tokenizer:** `Qwen/Qwen3-8B` at revision `b968826d9c46dd6066d109eabc6255188de91218`, the harness pin, downloaded from the Hugging Face Hub. Token counts are taken on the payload text alone, without special tokens added.
- **Generator:** `Qwen/Qwen3.5-397B-A17B` on Tinker, thinking off through its chat template (`enable_thinking=False`). Sampling: temperature 0.8, top_p 0.95, max_tokens 1024, one sample per call, seed per attempt starting at 0. Prompts carry the pending call and the reference output only, 450–950 Qwen3 tokens each.
- **GPU, driver, attention backend:** not applicable. This ticket generates and audits text, and Tinker exposes no KV cache. The model under test (Qwen3-8B) contributes only its tokenizer.
