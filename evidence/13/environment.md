# Environment for the issue #13 gate run

- **Repo commit.** `f1dd36c1fead48692de8a2799db629974a5174e2` (`run/commit.txt`), on branch
  `dev-author-b`. The committed batches under `scenarios/dev/` record the same commit in their
  manifests, because they were written from this working tree before the branch was committed.
  `run/gate.txt` compares the two manifests with `repo_commit` and `transformers_version` set
  aside, since those name the run and not the scenarios.
- **No GPU and no model.** Scenario generation loads the Qwen3 tokenizer and counts tokens; it
  runs no model and needs no CUDA. The `scenarios` dependency group installs transformers
  without torch, so every run prints "PyTorch was not found", which is expected.
- **Local machine.** macOS 26.5 on arm64 (Apple silicon), uv 0.11.19, Python 3.12.11.
- **Software.** transformers 5.2.0 and pydantic 2.14.1 from `uv.lock`'s `scenarios` group
  (`run/versions.txt`).
- **Tokenizer.** `Qwen/Qwen3-8B` at revision `b968826d9c46dd6066d109eabc6255188de91218`, the pin
  in `evn.harness.pins`, read from the local Hugging Face cache with `HF_HUB_OFFLINE=1`.
- **Provider.** None. No Tinker client exists in this repo yet, so the cached half of the
  paraphrase path ran against the hand-written stand-in response in
  `evidence/13/stand_in_cache.py`. `RESULT.md` records what that leaves unverified.
