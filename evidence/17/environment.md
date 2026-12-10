# Environment for the issue #17 gate run

- **Repo commit.** `run/commit.txt`, on branch `dev-author-b`.
- **No GPU and no model.** The grader calls nothing: it reads a scenario and a run record and
  returns a label. The gate therefore runs on the default dev environment, with no `gpu` group and
  no CUDA. `uv run pytest` covers every grader test; nothing in `tests/grader/` needs torch.
- **Where the real model text comes from.** `evidence/49/run/probe-out/runs.jsonl`, 211 Qwen3-8B
  generations recorded on a Colab A100-SXM4-40GB on 2026-11-07 at commit `71b964d`, with
  transformers 5.2.0, torch 2.11.0+cu126, kvpress at `2d66e747`, SDPA and eager backends, and
  Qwen3-8B at revision `b968826d9c46dd6066d109eabc6255188de91218`. `evidence/49/environment.md`
  holds that stack in full. `replay_probe.py` turns those generations into run records; it adds no
  model output of its own, and the two out-of-memory rows carry no generation and are skipped.
- **Local machine.** macOS 26.5 on arm64 (Apple silicon), uv 0.11.19, Python 3.12.11.
- **Software.** pydantic 2.14.1 from `uv.lock`'s default group (`run/versions.txt`).
- **Scenarios graded.** The three committed fixtures in `scenarios/fixtures/` and the committed dev
  batches `scenarios/dev/8k/` and `scenarios/dev/4k/` (192 scenarios each, from #13).
