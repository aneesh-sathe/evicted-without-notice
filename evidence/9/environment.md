# Environment for the issue #8 and #9 gate run

- **Repo commit.** `79e4597b4df6c928ab527dec6a0f4c0bd6f7ce5b` on branch `issue-8-9-kept-index-pinning`. `evn-colab up` uploaded that commit with `git archive`, and the manifest records the same commit.
- **Local machine.** macOS 27.2 on an Apple M2, uv 0.10.4, Python 3.12.10, google-colab-cli 0.7.5. The CLI ran with `COLAB_CLI_REQUEST_TIMEOUT=600` and `SSL_CERT_FILE` pointing at certifi's bundle, both set by `commands.sh`.
- **GPU.** NVIDIA A100-SXM4-40GB with 40960 MiB, driver 580.82.07, on a Colab runtime (`run-1/gate-out/gpu.csv`).
- **Remote software.** The `gpu` group from `uv.lock`: Python 3.12.3, torch 2.11.0+cu126 (CUDA 12.6), transformers 5.2.0, and kvpress 0.5.5 at commit `2d66e747719a7bf1b9276f2cae6d135b96b92fd7`. `run-1/remote-lock-check.txt` reports "Would make no changes", and `run-1/gate-out/freeze.txt` lists every package.
- **Attention backend.** SDPA for every run.
- **Model.** `Qwen/Qwen3-8B` at revision `b968826d9c46dd6066d109eabc6255188de91218`, in bfloat16 and non-thinking mode, with the 256-token decode budget. Per-token KV size is 147,456 bytes (`run-1/gate-out/probe/probe.json`).
- **Time and cost.** The runtime was up from about 15:32 to 15:39 local time on 2026-11-08, about 7 minutes including provisioning and install, or roughly 0.8 compute units at 6.73 per hour. The grid took 144 seconds of that. The displayed balance lags, so `run-1/usage-after.txt` doesn't show the full charge yet. `run-1/sessions-after.txt` shows no runtime left.

## The merged run in `run/`

- **Repo commit.** `67a23b797038b7b0f3df46588ad63759cdf8d052`, the branch merged with `main` (`run/commit.txt`). Claude ran it from a clean worktree on Author A's Mac, at his request.
- **GPU.** NVIDIA A100-SXM4-40GB with 40960 MiB, driver 580.82.07 (`run/gate-out/gpu.csv`). The remote software is the same locked `gpu` group (`run/remote-lock-check.txt`, `run/gate-out/freeze.txt`).
- **Time and cost.** The runtime was up from about 07:02 to 07:36 EST on 2026-11-10, or roughly 3.8 compute units. About 23 minutes of that went to the hung `remote-archive` call that `RESULT.md` describes. `run/sessions-after.txt` shows no runtime left.
