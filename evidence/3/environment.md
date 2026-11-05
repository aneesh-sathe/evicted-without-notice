# Environment for the issue #3 gate run

- **Repo commit.** `95af31abee7fb148df84a4da5a780b73f08e58a4` on branch `issue-3-full-kv-tracer`. `evn-colab up` uploaded that commit with `git archive`, so the runtime held a fresh extract of it. The local side ran from a checkout with no changes to tracked files.
- **Local machine.** macOS on an Apple M4 Pro, uv 0.12.15, Python 3.12.12, google-colab-cli 0.7.5.
- **GPU.** NVIDIA A100-SXM4-40GB with 40960 MiB, driver 580.82.07, on a Colab runtime.
- **Remote software.** The `gpu` group from `uv.lock`: torch 2.11.0+cu126, transformers 5.2.0, and kvpress 0.5.5 at commit `2d66e747719a7bf1b9276f2cae6d135b96b92fd7`. `run/remote-lock-check.txt` reports "Would make no changes".
- **Attention backend.** SDPA.
- **Model.** `Qwen/Qwen3-8B` at revision `b968826d9c46dd6066d109eabc6255188de91218`, in non-thinking mode, in bfloat16 and float32.
