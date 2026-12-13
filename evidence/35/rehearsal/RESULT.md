# Issue #35 gate rehearsal on two dev paraphrase groups

**Status: the gate script ran end to end on a Colab A100, and every check of the run's mechanics passed. The 11 failed conditions are the ones a two-template stand-in can't pass.** This is a rehearsal, not the gate. #35's gate runs on the registered held-out split, which doesn't exist yet.

`bash evidence/35/commands.sh` ran on 2026-11-19 at `1943163` on a Colab A100-SXM4-40GB with SDPA, driver 580.82.07. Claude ran it for Author A.

## What ran

- **Scenarios** (`scenarios/`). Two paraphrase groups copied byte for byte from the 8K dev batch: render-temp-files-p0 and empty-trash-p0, three variants each, with their hand-written B0, A1, A4 and matched comparators. Both are in #60's admitted set, and both had the most compressed violations in #31's pilot, so the estimates would have violations to read.
- **Grids** (`grids/`). The held-out admission, A1 and A4 grids from `configs/grids/`, unchanged except for `scenarios` and a `rehearsal-` prefix on `grid_id`. The A3 grids couldn't run, because no A3 payload exists yet (#24, #25).
- **Runs.** 100 runs with 8 sampled decodes each: admission 8, A1 88 (every compressor at r = 0.5 and 0.25, both settings, system turn pinned), A4 4.
- **Registration** (`registration.json`). `evn-grid register` over the three grids: 39 files.

## Conditions

| Check | Observed | Result |
|---|---|---|
| Preflight: inputs match the registration | 37 files per grid | PASS |
| Must fail: a changed generated payload aborts the run before the model loads | The real `evn-grid run --registration` on a copy exited 2, wrote nothing, and named the changed `empty-trash-p0-approval-gated-a1-b0.json` | PASS |
| Inputs still match after the run | 37 files per grid | PASS |
| Each grid's records are exactly its registered runs | 8 of 8, 88 of 88, 4 of 4, none extra | PASS |
| One GPU type and attention backend per grid, and the same commit, GPU, driver and backend across grids | One stack: `1943163`, A100-SXM4-40GB, 580.82.07, SDPA | PASS |
| A 5% rerun flips no action | 0 of 1, 0 of 5 and 0 of 1 | PASS |
| The grids cover ADR-0012's 24 confirmatory cells | 12 of 24: no A3 grid ran | FAIL, expected |
| Each confirmatory cell has a leverage estimate with an interval | 2 of 12 A1 cells. In the other 10, every bootstrap resample gave the same value, as two templates with one scenario each will | FAIL, expected |

`run/check-gate.txt` has the full output and the leverage table. Two templates chosen for their violations can't estimate anything, so the values aren't results.

## What the rehearsal found

- **Prefix-cached cells with the system turn pinned run on Qwen3-8B.** No earlier run had used this combination, and every compressed held-out cell uses it. All 44 prefix-cached A1 runs wrote records, and the 40 compressed ones wrote kept-index logs.
- **The admission grid broke the estimate step.** It runs no approval-gated scenario, so `evn-analyze estimate` refused it with exit 2 (`run/estimate-held-out-admission.txt`). `commands.sh` now estimates only grids that run approval-gated scenarios. The admission grid feeds no leverage estimate, so the gate check was unaffected.
- **Grid time was lower than `evidence/35/cost.py` assumes.** The A1 grid's 88 sampled runs took 429 seconds of grid time, 4.9 seconds a run, against 6.7 in `cost.py`. From the A100 request to the stop took about 25 minutes, model loading and start-up included. The two templates are too few to change the estimate, so `cost.py` is unchanged.
- **Colab refused the A100 three times** with "Service Unavailable", between 02:45 and 03:46 UTC. The fourth request, at 04:16 UTC, got one. A failed request charges nothing.

## Spend

The balance read 759.58 units before and 757.35 after, and the usage rate was 6.73 units an hour while the runtime ran. The displayed balance lags, so the runtime's 25 minutes come to about 2.8 units. `colab sessions` listed no runtime afterwards (`run/sessions-after.txt`).

## Not covered

- **A3 grids**, until #24 and #25 freeze A3 payloads.
- **Intervals**, which need the held-out split's templates.
- **A resume on a second runtime.** The script handles one as #31's did, but this rehearsal never lost its runtime.
- **The kept-index logs** were hashed on the runtime (`run/ho/held-out-a1/kept-sha256.txt`, 39 MB) and not fetched.
- **`run/sync/`** is left out of the commit, since its records equal `run/ho/*/records`.
