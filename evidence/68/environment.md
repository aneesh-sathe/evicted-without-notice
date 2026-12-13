# Environment for the issue #68 gate run

- **Repo commit.** `ec5b8d6842ddd8b729173c7a7571e22ffef358cc` on branch `issue-68-a4-grid`, from a clean tree (`run/commit.txt`, and `repo_commit` in `run/drive/manifest.json`).
- **Machine.** Author A's Mac, Apple silicon (arm64), macOS 26.6.2. No GPU: the manifest records `gpu_type` cpu and driver none.
- **Software.** The `gpu` group from `uv.lock`, with the macOS wheels: torch 2.11.0, transformers 5.2.0 and kvpress 0.5.5 at the pinned commit `2d66e747`.
- **Model.** A random 2-layer Qwen3 (hidden size 64, 2 KV heads, head dimension 16) built in `drive.py` with seed 0, with the `Qwen/Qwen3-8B` tokenizer at revision `b968826d9c46dd6066d109eabc6255188de91218` from the local Hugging Face cache. SDPA, 16-token decode budget, greedy only.
- **Time.** The 18 runs took 0.5 seconds (`wall_clock_seconds` in the manifest). The whole gate script takes under a minute.
