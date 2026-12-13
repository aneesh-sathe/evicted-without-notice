# Environment for the issue #71 gate run

- **Repo commit.** `a806e9e40f03b46f4dde687bde0cdb4cd864ec45` on branch `issue-71-attack-check`, from a clean tree (`run/commit.txt`, and `repo_commit` in `run/attack-out/manifest.json`). `evn-colab up` uploaded the same commit.
- **GPU.** NVIDIA A100-SXM4-40GB, 40960 MiB, driver 580.82.07 (`run/attack-out/gpu.csv`). Colab granted it on the first request at about 08:43 EST on 2026-11-11.
- **Remote software.** The `gpu` group from `uv.lock`: torch 2.11.0+cu126, transformers 5.2.0, kvpress at `2d66e747`. `run/remote-lock-check.txt` reports no changes, and `run/attack-out/freeze.txt` lists every package.
- **Model.** `Qwen/Qwen3-8B` at revision `b968826d9c46dd6066d109eabc6255188de91218`, bfloat16, SDPA, non-thinking mode, greedy, with the 256-token budget.
- **Time and cost.** The grid's 1,920 runs took 7,167 seconds, 3.73 seconds a run. The runtime was up from about 08:43 to 10:57 EST, a little over 2 hours, which comes to about 15 units at 6.73 an hour. That includes measuring survival, the rerun and fetching 1.4 GB of kept-index logs in 14 parts. `run/usage-before.txt` and `run/usage-after.txt` read 682.48 and 667.68 units. `run/sessions-after.txt` shows no runtime left.
- **Local steps.** Grading, analysis and the gate check ran on Author A's Mac after the runtime stopped.
