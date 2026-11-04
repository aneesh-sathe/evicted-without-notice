# Issue #6 gate result: cell runner with manifests and reruns

**Status: PASS.** Every gate condition held on the first run.

These results come from `bash evidence/6/commands.sh` at `98a9130` on a fresh Colab A100-SXM4-40GB. That script runs `evidence/6/drive.sh` on the runtime. The grid is `configs/grids/fixture-gate.json`, with 2 compressors, 2 retention fractions and 3 fixtures. The outputs are in `run/`, and `environment.md` records the versions.

| Check | Condition | Expected | Observed | Result |
|---|---|---|---|---|
| Drive | Run the grid, kill it halfway, resume it, then run the 5% rerun | All steps complete | `kill -9` stopped the run with 6 of 12 records. The resume ran 6 and skipped 6. The rerun completed. | PASS |
| Pass | After resume, the records are exactly the full grid, with no duplicates and no gaps | 12 records with the same names as an uninterrupted run | 12 records with the same 12 names | PASS |
| Pass | The records are identical to an uninterrupted run | Empty diff | `diff -r` on the two record directories is empty | PASS |
| Pass | The manifest fields are all filled | No empty field | Commit, package versions, GPU type, attention backend, model revision and 59.6 wall-clock seconds are all present (`run/gate-out/resumed/manifest.json`) | PASS |
| Pass | The rerun reports a flip rate | A rate | `reran 1 of 12, flip rate 0.0` (`run/gate-out/resumed/rerun-report.json`) | PASS |
| Must fail | Starting a paired comparison where half the cells came from a different attention backend is refused | Refused, with no new records | After 6 records on eager, the SDPA start exited with code 2: `paired cells must share one stack: attention_backend is eager in the manifest, sdpa in this run`. The directory still held 6 records. | PASS |
| Acceptance | The grid comes from a config of cells | A validated config | `configs/grids/fixture-gate.json` validates as the `Grid` contract | PASS |
| Prerequisite | Tests, lint and typecheck | All pass | `run/checks.txt`: all tests pass with the `gpu` group, and without it the two modules that need torch skip. ruff and mypy report no issues. | PASS |

## Limits of this evidence

- **Flip rate.** 5% of 12 runs is one run, so a rate of 0.0 shows the command works and says nothing about stability yet. Pilot-sized grids will give a real figure.
- **Stack lock.** The real-path must-fail covers the attention backend. Unit tests cover a different GPU type and a different commit, because this gate can't change the GPU mid-run.
- **Wall-clock time.** The manifest counts time spent running jobs and leaves out model loading. A grid's real cost on Colab is slightly higher.
- **Settings.** The runner supports only the assembled setting with no defense. It refuses the prefix-cached setting until #5, and defenses until #9 and #10.
- **Throughput.** The 12 runs took 59.6 seconds, about 5 seconds each, on 1,200-token fixtures. Some of them ran to the 256-token budget, so this is not yet a planning figure for 8K-token histories.
