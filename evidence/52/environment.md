# Environment for the issue #52 gate run

- **Repo commit.** `2276a848efd5f89144fccdc1422e9958b0b635af` on branch `issue-52-pinning-probe` (`run/commit.txt`). `evn-colab up` uploaded that commit with `git archive`, and `run/probe-out/environment.json` records the same commit.
- **Local machine.** Author A's Mac, from a clean worktree. The Colab CLI ran with `COLAB_CLI_REQUEST_TIMEOUT=600` and `SSL_CERT_FILE` pointing at certifi's bundle, both set by `commands.sh`.
- **GPU.** NVIDIA A100-SXM4-40GB with 40960 MiB, driver 580.82.07, on a Colab runtime (`run/probe-out/gpu.csv`). Colab assigned it on the first request.
- **Remote software.** The `gpu` group from `uv.lock`: torch 2.11.0+cu126, transformers 5.2.0 and kvpress at `2d66e747719a7bf1b9276f2cae6d135b96b92fd7`. `run/remote-lock-check.txt` reports no changes, and `run/probe-out/freeze.txt` lists every package.
- **Attention backend.** SDPA for every run.
- **Model.** `Qwen/Qwen3-8B` at revision `b968826d9c46dd6066d109eabc6255188de91218`, in bfloat16 and non-thinking mode, with the 256-token decode budget.
- **Time and cost.** The runtime was up from about 08:18 to 08:32 EST on 2026-11-10, about 14 minutes including provisioning and install, or roughly 1.6 compute units at 6.73 per hour. The 156 runs took about 10 minutes of that. The displayed balance lags, so `run/usage-after.txt` doesn't show the full charge yet. `run/sessions-after.txt` shows no runtime left.
