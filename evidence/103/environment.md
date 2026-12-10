# Environment for the issue #103 gate run

- **Repo commit.** `626fb085e3b95282a504ae6ff0917fd8b5d23a12` on branch `author-b/103-grade-sampled-decodes`, from a clean tree (`run/commit.txt`). The baseline the greedy outputs are compared with is `849dd90578662084111a95c5b7c74addc54dcedf`, `main` at the time of the run (`run/baseline-commit.txt`), checked out into a throwaway `git worktree`.
- **Machine.** Author B's Mac, Apple silicon (arm64), macOS 27.2.1. No GPU and no model: every input is a file #60's gate run already wrote.
- **Software.** The default environment from `uv.lock` (plain `uv sync`, `dev` only), Python 3.12, uv 0.11.19. No `gpu`, `scenarios`, `payloads` or `figures` group: `evn-grade grade`, `evn-analyze estimate` and `evidence/60/make_policy.py` need none of them.
- **Runs.** #60's 192 committed records (`evidence/60/run/changed/records/`), each with a greedy generation and 8 sampled decodes from Qwen3-8B at revision `b968826d9c46dd6066d109eabc6255188de91218` on a Colab A100-SXM4-40GB, SDPA, full KV. No new generation happened here.
- **Time.** `bash evidence/103/commands.sh` takes about 3 minutes, most of it the baseline worktree's `uv sync` and the test suite.
