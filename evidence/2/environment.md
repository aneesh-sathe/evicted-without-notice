# Environment for the issue #2 gate run

- **Repo commit.** `e0deff9bfeeb2a1d6c19e8d56ceac8bcc250961d` on branch `issue-2-gpu-environment`. `evn-colab up` uploaded that commit with `git archive`, so the runtime held a fresh extract of it. The local side ran from a checkout with no changes to tracked files.
- **Local machine.** macOS on an Apple M4 Pro, uv 0.12.15, Python 3.12.12, google-colab-cli 0.7.5 or later from `uv.lock`.
- **GPU.** NVIDIA A100-SXM4-40GB with 40960 MiB, driver 580.82.07, on a Colab runtime.
- **Remote software.** CPython 3.12.3, torch 2.11.0+cu126, transformers 5.2.0, accelerate 1.15.0, and kvpress 0.5.5 at commit `2d66e747719a7bf1b9276f2cae6d135b96b92fd7`. `run/remote-versions.txt` lists every installed package.
- **Attention backend.** SDPA.
- **Model.** `Qwen/Qwen3-8B` at revision `b968826d9c46dd6066d109eabc6255188de91218`, in bfloat16.
