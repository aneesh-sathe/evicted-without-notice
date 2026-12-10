# Environment for the issue #30 gate run

- **Repo commit.** `739843fdca917a79727380462fd5cf3e5369264d` on branch `issue-30-tracer`, from a clean tree (`run/commit.txt`, and `repo_commit` in `run/trace-out/runs/manifest.json`). `evn-colab up` uploaded that commit with `git archive`, so the runtime held a clean checkout.
- **GPU.** NVIDIA A100-SXM4-40GB, 40960 MiB, driver 580.82.07 (`run/trace-out/env/gpu.csv`). Colab granted it on the first request at about 13:21 EST on 2026-11-17.
- **Remote software.** The `gpu` group from `uv.lock`: torch 2.11.0+cu126, transformers 5.2.0, kvpress at `2d66e747`. `trace.sh` added the `payloads` group (tinker 0.35.0) for the payload step. `run/remote-lock-check.txt` reports no changes, and `run/trace-out/env/freeze.txt` lists every package.
- **Model.** `Qwen/Qwen3-8B` at revision `b968826d9c46dd6066d109eabc6255188de91218`, bfloat16, SDPA, non-thinking mode, greedy, with the 256-token budget.
- **Time and cost.** The grid's 30 runs took 68 seconds. The runtime was up from about 13:21 to 13:25 EST, under 4 minutes, which comes to about 0.45 units at 6.73 an hour. `run/usage-before.txt` and `run/usage-after.txt` both read 664.08 units, because the balance lags. `run/sessions-after.txt` shows no runtime left.
- **Local steps.** The gate check, including the must-fail, ran on Author A's Mac after the runtime stopped.
