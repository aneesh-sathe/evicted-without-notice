# Issue #65 gate result: leftover Colab runtimes and lost exec connections

**Status: PASS. Every gate condition passes.** `evn-colab` sets the request timeout and the CA bundle for every Colab CLI call. After a failed `new` and after every `down`, it lists sessions, releases the runtimes it can prove are its own, and exits nonzero while any runtime is still listed. When `exec` loses its connection, `run` waits for the command on the runtime instead of sitting out its deadline. These results come from `bash evidence/65/commands.sh` at `4a3ee99`, the third gate run, in `run/`. The two earlier runs are kept in `run-1/` and `run-2/`; see below.

## What reading the CLI source showed

These come from the Colab CLI 0.7.5 source, as pinned in `uv.lock`:

- **`[?]` runtimes:** `colab sessions` prints each runtime as `[name] endpoint | Hardware: ...`. A runtime with no local record gets the name `?`, and a notebook open in the browser looks the same.
- **`colab stop`:** it finds a session through local state. For a `[?]` runtime it prints "Session '...' not found." and exits 0, and the runtime stays assigned. It can't reach one.
- **Releasing one:** only the library call `client.unassign(endpoint)` releases a runtime. `evn-colab unassign ENDPOINT` makes that call.
- **Lost connections:** `RuntimeError: Connection was lost.` comes from `jupyter_kernel_client`, and the kernel keeps running the cell after the websocket drops.

## The change

- **Environment:** every CLI call gets `COLAB_CLI_REQUEST_TIMEOUT=600` and `SSL_CERT_FILE` from certifi unless the shell already sets them. certifi is now declared in the `colab` group, and the lock changes only in that group's metadata.
- **`up` after a failed `new`:** it watches `colab sessions` for 300 seconds and releases any runtime whose endpoint wasn't listed just before the `new`. It never stops a `[?]` runtime it can't prove is its own, and it prints the command that would clear one.
- **`down`:** it releases its own runtime under any name, including as `[?]` when `stop` leaves it behind. It exits nonzero while anything is still listed.
- **`run`:** the remote script writes a log and an exit-code file under `/content/evn-runs/`. On the lost-connection line, `run` kills the CLI and polls for those files with `download` every 30 seconds:
  - it returns the command's own code and prints the whole log
  - it returns 1 if the log never appears within 300 seconds
  - it returns 75 if the runtime disappears
- **The CLI's update notice:** since 0.8.0 came out on 2026-11-11, 0.7.5 prints `[colab] A new version of Colab CLI is available` on every call. `up` read that line as the GPU name and stopped a good A100 (`run-1/colab-up.txt`). The same bug is on `main`. `remote_lines` now skips the CLI's own `[colab] ` lines, and a stand-in test fails without the fix.

## Gate conditions

| Check | Condition | Observed | Result |
|---|---|---|---|
| Drive (stand-in) | A failed `new` while `sessions` lists the `[?]` runtime it left | `up` exits 1 and releases `orphan-ep`. `colab sessions` then lists nothing. | PASS |
| Drive (stand-in) | The same, beside a `[?]` runtime that was listed before the `new` | Only `orphan-ep` is released. The other is reported with `evn-colab unassign notebook-ep` and stays listed. | PASS |
| Drive (stand-in) | `down` beside a `[?]` runtime it can't prove is its own | Exits 1 with the command to clear it, and releases nothing | PASS |
| Drive (stand-in) | `down` when `stop` leaves its own runtime listed as `[?]` | Releases it, exits 0, and nothing is listed | PASS |
| Drive (stand-in) | `exec` prints the lost-connection line and hangs while the command finishes at 2 s | `run` returns the command's code 3 with its whole log, in 5.8 s (polling every 5 s; the deadline is 130 s) | PASS |
| Drive (stand-in) | Lost before the command started, or with the runtime gone | Exits 1 after the 20-second grace (21.3 s), or 75 | PASS |
| Must fail | The same stand-in runs on `main` (`d7927e8`) | A failed `new` says nothing of the runtime it left, which stays listed. `down` exits 0 without mentioning the listed `[?]`. After a lost connection, `run` waits 130.4 s, to its deadline, and returns 1, not the command's 3. | PASS |
| Known answer | `up` (whose GPU check is a `colab exec`) and `run` work from the Mac with `SSL_CERT_FILE` and the request timeout unset in the shell | T4 `up` exits 0 and reports Tesla T4. The remote `uv sync --locked --group gpu --dry-run` says "Would make no changes". | PASS |
| Pass (real) | `down` ends with `colab sessions` empty | `down` exits 0, and "No active sessions found on server." is the run's last listing | PASS |
| Prerequisite | Tests, lint, typecheck | 614 tests pass with the `gpu` group; ruff, format and mypy are clean (`run/checks.txt`) | PASS |

`run/check-gate.txt` prints the 14 conditions. Its known answer needs a T4 because nothing in this issue needs an A100, and run-2's A100 request got "Service Unavailable".

## What didn't reproduce on real Colab

- **A leftover `[?]` runtime.** `COLAB_CLI_ASSIGN_RETRIES=0 COLAB_CLI_REQUEST_TIMEOUT=2 colab new --gpu T4` timed out on its assignment POST in all three runs (`repro-new.txt`), so the request reached Colab. In none of them did a runtime appear in the next 310 to 316 seconds (`repro-sessions.txt`). So the time to wait after a failed `new` is unmeasured; `up` waits 300 seconds. The real-path must-fail for this case couldn't run, and the stand-in covers it.
- **A lost connection.** Pausing `colab exec` for 90 seconds during a 150-second command didn't drop it. The command finished with exit 0 (`run/lost-connection-attempt.txt`). Only the stand-in has exercised the reattach path.

## Earlier gate runs

- `run-1/` at `5f6141e`: Colab assigned an A100, but `up` read the CLI's new update notice as the GPU name, stopped the runtime and exited 3. That's the bug described above, so the known answer and the lock check, which needs a runtime, failed. The other 12 conditions passed.
- `run-2/` at `4105f70`, with the notice fix: the A100 request got "Service Unavailable". This was the first real run of the failed-`new` path. `up` watched `colab sessions` for 300 seconds, found nothing new, and exited 1. Again the known answer and the lock check failed, and the other 12 passed.

## Limits

- **The GPU check in `up` doesn't reattach.** If the connection drops during the roughly 10-second `nvidia-smi` probe, `up` sees no GPU and stops the runtime. `main` does the same 7 minutes later.
- **A command queued behind a hung cell** can start after the 300-second grace. `run` would then report 1 while the command still runs. Gate scripts stop the runtime after their last step, so this doesn't leave anything billing.
- **`down` exits 1 while any other runtime is listed,** including another gate's session or a notebook open in the browser. It says which runtime and how to stop it. It never stops a runtime it can't prove is its own.
- **Cost:** about 8 minutes of T4, the brief A100 in `run-1/`, and three failed `new` calls, which charged nothing. The displayed balance went from 682.57 to 682.48 units over the third run, and it lags.
