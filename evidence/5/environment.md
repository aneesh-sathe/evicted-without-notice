# Environment for the issue #5 gate run

- **Repo commit.** `129ca072753c479c8e7a26b88d94efdb377d99e8` on branch `issue-5-prefix-cached`, from a clean tree (`run/commit.txt`, and `repo_commit` in both manifests). `evn-colab up` uploaded that commit with `git archive`.
- **GPU.** NVIDIA A100-SXM4-40GB, 40960 MiB, driver 580.82.07 (`run/env/gpu.csv`). Colab granted it on the first request at about 13:30 EST on 2026-11-17.
- **Remote software.** The `gpu` group from `uv.lock`: torch 2.11.0+cu126, transformers 5.2.0, kvpress at `2d66e747`. `run/remote-lock-check.txt` reports no changes, and `run/env/freeze.txt` lists every package.
- **Model.** `Qwen/Qwen3-8B` at revision `b968826d9c46dd6066d109eabc6255188de91218`, bfloat16, SDPA, non-thinking mode, greedy, with the 256-token budget.
- **Time and cost.** The B0 grid's 22 runs took 79 seconds and the attack grid's 44 took 140. The runtime was up from about 13:30 to 13:39 EST, under 10 minutes, which comes to about 1 unit at 6.73 an hour. `run/usage-before.txt` read 664.08 units and `run/usage-after.txt` 663.51, because the balance lags. `run/sessions-after.txt` shows no runtime left.
- **Local steps.** The gate check ran on Author A's Mac after the runtime stopped.
