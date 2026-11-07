# Issue #50 gate result: long grids on Colab

**Status: every condition holds.** These results come from `bash evidence/50/commands.sh` at `5f8ef77` on Colab A100-SXM4-40GB runtimes with driver 580.82.07. `environment.md` records the stack.

An earlier run at `f8d614d`, kept in `run-1/`, also passed every condition but showed two faults. Every poll logged "sync files not there yet" while records were arriving, and a slow poll was followed by a burst of catch-up polls. `38a8ae9` fixed both. That run also reported 0 repeated runs only because the stopped runtime still answered a download, so the gate now also checks what a runtime that died at the stop would have cost.

The gate names the fixture grid, but its 12 runs finish in about 35 seconds, too fast to stop partway between 15-second polls. The drive uses `configs/grids/sync-gate.json` instead: the same three fixtures across all six arms and three r values, 48 runs.

| Check | Condition | Expected | Observed | Result |
|---|---|---|---|---|
| Drive | Start the grid on a Colab A100, stop the runtime partway with `colab stop`, provision a new runtime and resume from the synced records | The loss is noticed and the resume finishes | `evn-colab run --sync` exited 75 two seconds after the stop. The resume on a second runtime ran 23 runs and skipped 25. | PASS |
| Pass | The final records are byte-identical to an uninterrupted run | 48 identical | 48 of 48 identical | PASS |
| Pass | No more than one sync interval of runs is repeated | Every repeated run finished in the last 15 seconds before the stop | No run finished before the stop was repeated, because the poll after the stop still downloaded from the stopped runtime. Had it died at the stop, 2 would have been repeated, finished 13.2 and 11.7 seconds before it. | PASS |
| Pass | The manifest names the driver | The runtimes' driver | `580.82.07`, as nvidia-smi reported on both runtimes | PASS |
| Must fail | `evn-colab up` told to expect a different GPU refuses and stops the runtime | Exit 3, no runtime left | "Colab assigned NVIDIA A100-SXM4-40GB, not NVIDIA H100 80GB HBM3; stopping evn-gate-50-wrong", exit 3, and `colab sessions` lists nothing | PASS |
| Must fail | A resume with a different recorded driver is refused | Refused | "driver_version is 000.00.00 in the manifest, 580.82.07 in this run", exit 2 | PASS |
| Evidence | Sync log, record counts before and after the loss, the diff, both refusals, no runtime left | All present | `run/synced/sync-log.txt`, `run/synced-at-loss.txt` (25 records), `run/second-grid.txt`, `run/check-gate.txt`, `run/wrong-gpu-up.txt`, `run/tampered-grid.txt`, `run/sessions-after.txt` | PASS |
| Prerequisite | Tests, lint and typecheck | All pass | `run/checks.txt` | PASS |

## How it works

- **On the runtime.** `evn-grid run --sync` keeps `OUT/sync/` current. After every record it rewrites `open.tar.gz`, which holds the records finished since the last sealed batch. Every 200 records it seals them into a numbered batch listed in `INDEX`.
- **On the Mac.** `evn-colab run --sync OUT LOCAL --sync-seconds N` starts a poll every N seconds. Each poll downloads `open.tar.gz` first, then `INDEX` and any batch the Mac lacks, so every record finished before a poll starts arrives in that poll. A record that differs from the Mac's copy stops the sync.
- **A lost runtime.** After each poll, `evn-colab` checks `colab sessions`. Once the session is gone, it stops waiting on the remote command and exits 75.
- **Resuming.** `evn-colab push LOCAL OUT` uploads the synced records to a new runtime, with a list of the records the Mac already has so they aren't sent back. The same `run --sync` then resumes the grid.
- **The stack.** `evn-colab up` refuses and stops any runtime whose GPU isn't `pins.GPU_TYPE`. Manifests record the NVIDIA driver, and `check_stack` refuses a resume on a different one.

## Findings

- **Downloads run alongside a remote command.** `colab download` uses the Jupyter Contents API, not the kernel. On a CPU runtime it took about a second per file while an exec held the kernel.
- **`colab download` exits 0 when the file is missing.** It only prints "Download failed". `evn-colab fetch` reported success on a missing file before this ticket. It now checks that the file arrived.
- **`colab stop` doesn't end a running exec at once.** On a CPU runtime the exec kept streaming for about 50 seconds after the stop. On an A100, the poll 1.7 seconds after the stop still got the open archive but not the index. `colab sessions` dropped the session at once both times, so that's what `evn-colab` watches.
- **Syncing adds at most 2% to run time.** The same jobs took 94.8 seconds synced and 94.4 unsynced on one pairing, and 93.0 against 91.2 on the other.
- **Polls slow down while a runtime loads the model.** During the grid, polls started 13.8 to 16.1 seconds apart. While a runtime loaded Qwen3-8B, single polls took 25 to 51 seconds, and one of them overlapped the first records. So a lost runtime loses at most one interval or one slow poll, whichever is longer.
- **Cost.** Each gate run took about 11 A100-minutes, about 1.3 units. The refused runtime lived about 7 seconds.

## Limits

- **A simulated loss.** `colab stop` is not a reclaim. A reclaimed runtime may fail downloads at once, which the hard-loss check models, or leave the exec hanging, which the cancel handles.
- **Large pushes are untested.** `push` sends every record in one upload, and the gate pushed 25 records. A grid of thousands of records should still fit in one request at about 1 KB per record, but it hasn't been tried.
- **A driver change stops a resume.** If Colab updates its driver in the middle of a grid, the grid can't resume and has to restart in a new directory. That's what the study's stack pinning requires.
- **Only 15-second polls were measured.** The default is 60 seconds.
