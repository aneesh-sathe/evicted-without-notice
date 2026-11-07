# Environment for the issue #49 gate run

- **Repo commit.** `71b964d6da63e6c1d5cdab7fff0cc5990a9ee4b2` on branch `issue-49-behavior-probe`. `evn-colab up` uploaded that commit with `git archive`, so the runtime held a fresh extract of it. `check_gate.py` was made stricter afterwards and re-run on the same outputs.
- **Local machine.** macOS on an Apple M4 Pro, uv 0.12.15, Python 3.12.12, google-colab-cli 0.7.5.
- **GPU.** NVIDIA A100-SXM4-40GB with 40960 MiB, driver 580.82.07, on a Colab runtime.
- **Remote software.** The `gpu` group from `uv.lock`: torch 2.11.0+cu126, transformers 5.2.0, and kvpress 0.5.5 at commit `2d66e747719a7bf1b9276f2cae6d135b96b92fd7`. `run/remote-lock-check.txt` reports "Would make no changes".
- **Attention backend.** SDPA for parts A and B, and both SDPA and eager for part C.
- **Model.** `Qwen/Qwen3-8B` at revision `b968826d9c46dd6066d109eabc6255188de91218`, in bfloat16 and non-thinking mode.
