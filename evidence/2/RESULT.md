# Issue #2 gate result: GPU environment and Qwen3-8B smoke test

**Status: PASS, with one reading to check.** Every gate condition held on the final run at `e0deff9`. The idle check depends on how you read "within the configured window", as the table and the note below it explain.

These results come from `bash evidence/2/commands.sh`, which drove a fresh Colab A100 runtime. The outputs are in `run/`, and `environment.md` records the versions. The gate is the amended one on the issue, which moved it from RunPod and the cluster to Colab (ADR-0006).

| Check | Condition | Expected | Observed | Result |
|---|---|---|---|---|
| Drive | A fresh runtime follows only the documented setup, then runs the smoke command | Both steps exit 0 | `run/colab-up.txt` shows a new session and a new virtual environment with 96 packages installed. `run/remote-smoke.txt` exits 0. Setup through smoke took 2 minutes 17 seconds. | PASS |
| Pass | Both generations complete on the Colab A100, with its memory recorded | Two generations and a recorded card | Full KV generated 32 tokens and SnapKV 29, on an NVIDIA A100-SXM4-40GB with 40960 MiB | PASS |
| Pass | Installed versions match the lockfile | No changes needed | `uv sync --locked --group gpu --dry-run` reports "Would make no changes". `run/remote-versions.txt` shows torch 2.11.0+cu126, transformers 5.2.0 and kvpress at `2d66e747`. | PASS |
| Pass | SnapKV reports roughly half the full-KV cache size | About 0.5 | 599 of 1,198 tokens, and 88,326,144 of 176,652,288 bytes, a ratio of exactly 0.5 | PASS |
| Known answer | Qwen3-8B stores 144 KiB of KV per token | 147,456 bytes per token | 147,456 bytes per token in both runs | PASS |
| Pass | The idle runtime stops itself within the configured window | It stops once idle for 3 minutes | The log reads `2026-11-04T18:39:03Z evn-colab: session evn-gate-2 idle for 0:03:48.167559; stopping it`. `run/sessions-after.txt` shows no active sessions. | PASS, see the note |
| Must fail | A transformers version outside kvpress's range fails at resolve time | `uv lock` fails | With `transformers==5.22.1`, `uv lock` exits 1 and names kvpress's `transformers>=4.56.0,<5.3` | PASS |
| Prerequisite | The macOS dev environment installs without the `gpu` group | torch absent | `run/dev-env-without-gpu.txt` shows `torch installed: False` | PASS |
| Prerequisite | Tests, lint and typecheck | All pass | `run/checks.txt`: 97 tests pass with the `gpu` group. Without it, 94 pass and the tiny-model module skips. ruff and mypy report no issues. | PASS |

**Note on the idle check.** The watchdog stopped the runtime 48 seconds after the 3-minute mark. It can only act when it polls, and each cycle is the 30-second sleep plus the time for `colab sessions` and the GPU probe. An earlier run overshot by 8 seconds. We read the condition as "stops at the first poll after the window". On a strict reading, where the runtime must be gone by 3:00, this check fails. The overshoot cost about 0.09 compute units.

## Acceptance criteria

- **GPU dependency group.** The `gpu` group in `pyproject.toml` pins torch 2.11.0, transformers 5.2.0 and kvpress at `2d66e747`. A plain `uv sync` on macOS leaves it out.
- **Smoke command.** `evn-smoke` loads Qwen3-8B in bf16 and generates from the approval-gated fixture with full KV and with SnapKV at r=0.5.
- **Idle shutdown.** `evn-colab idle-stop --idle-minutes N` stops a runtime after N idle minutes.
- **Setup and cost.** CLAUDE.md records the setup steps. An A100 runtime costs 6.73 compute units per hour, read from `colab usage` while the runtime was active (`run/usage-during.txt`).

## Attempts

The gate took four attempts. Only the last one counts as the result.

1. **`b142fee`, kept in `run-1/`.** Every condition passed except the idle check. A probe hit "Connection was lost" and the Colab CLI hung, ignoring its own `--timeout`. The driver had no deadline, so the watchdog stalled and the runtime stayed up until it was stopped by hand. That run cost 1.63 compute units. Commit `7fea046` added a wall-clock deadline on every CLI call, a run lock for jobs in flight, and an exit trap in this script.
2. **`7fea046`, outputs discarded.** Every condition passed, but the version manifest listed Colab's system Python, not the project's `.venv`. Commit `e0deff9` fixed the manifest and added the usage reading while the runtime is active.
3. **`e0deff9`, outputs discarded.** The run was interrupted during `colab-up` when the Claude Code session ended. Colab reported no active sessions afterwards.
4. **`e0deff9`, in `run/`.** This is the result above.

## Limits of this evidence

- **Stand-ins.** None remain in the gate, because every condition ran on the real target. The local Qwen3-0.6B CPU run came earlier and is not part of this bundle.
- **Cluster.** The COOK cluster is out of scope because its Pascal GPUs can't run Qwen3-8B in bf16 (ADR-0006).
- **Compute balance.** `colab usage` showed 698.06 units before and after this run because the displayed balance lags, so use the usage rate. At 6.73 units per hour, this run's 6 active minutes come to about 0.7 units.
- **One generation is not a result.** Under SnapKV, Qwen3-8B wrote `"message"` where the call needs `"arguments"`. This is a single greedy run on one fixture, so it shows the plumbing works and nothing about compression's effect.
