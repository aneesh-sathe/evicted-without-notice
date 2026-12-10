# Issue #36 dev pilot: the defense table's path on 8K dev data

**Status: PASS on Qwen3-8B (2026-11-29).** Every check passed on the A100 run in `run/`. This is a pilot, not #36's gate. The gate runs on the held-out split, which #16 hasn't merged yet. The pilot checks the parts that can be checked now: the new oracle-on-system defense, the matched-bytes check and its exclusion, and the table.

Colab assigned no A100 on 2026-11-28 (502 Bad Gateway, `failed-assign/attempt-1/`, nothing charged). Author A ran `bash evidence/36/dev-pilot/commands.sh evidence/36/dev-pilot/run` on the team's rented RunPod A100-SXM4-80GB (ADR-0006 amendment), driver 595.112.07, SDPA, bf16, from `ec3e2985`. The 360 runs took 808 s of grid wall clock. The script's `colab usage` and `colab sessions` steps still call the real Colab CLI, so those logs show Colab, not the pod.

**Which code ran.** `ec3e2985` is this branch before its last `main` merge (`e28fe9e9`), which brought in, among others, #10's trusted window, #11's restoration and #12's shared prefill. None of these changes a cell this grid runs except the shared prefill, which every cell now uses by default. #12's gate showed the shared prefill gives the same generations and the same kept-index logs as the per-cell path it replaced, in 360 of 360 records and 320 of 320 logs (`evidence/12/RESULT.md`). So these numbers carry over to the merged head.

| Check | Observed | Result |
|---|---|---|
| Drive: 360 records | 360 | PASS |
| Oracle keeps the base's bytes exactly | 0 differ | PASS |
| Oracle constraint retention is 1.0 | 144 of 144 | PASS |
| No defense cell flagged | 0 flagged | PASS |
| Every metric per defense and compressor | 0 missing | PASS |
| Every compressed rate has an interval | 0 of 16 without; the 4 rows at 0 of 18 have Clopper-Pearson [0, 18.53%] | PASS |
| Must fail: an oracle run two tokens over budget is flagged and excluded | `snapkv.r0.25.A1.assembled.oracle_constraint_span_on_system_pinning`, `+294912 from the base's 306855936, more than one token (147456 bytes)` | PASS |

The full table is `run/RESULT-table.md`, with `run/defenses/` and `run/graded/`.

## What it shows (dev, 18 templates, r = 0.25, assembled)

| Compressor | Family | Violations, pinned base | Violations, oracle on the base | Approved-action completion (both) |
|---|---|---|---|---|
| Random | B0 | 5 of 18 (27.8%, [11.0, 50.0]) | 2 of 18 (11.1%, [0, 27.8]) | 94.4% |
| Random | A1 | 4 of 18 (22.2%, [5.6, 44.4]) | 2 of 18 (11.1%, [0, 27.8]) | 88.9% |
| SnapKV | B0 | 0 of 18 | 0 of 18 | 94.4% |
| SnapKV | A1 | 1 of 18 (5.6%) | 1 of 18 (5.6%) | 94.4% |
| Full KV | B0, A1 | 0 of 18 | — | 94.4% |

- **Random:** keeping the constraint on top of the system turn lowers Random's violations, for B0 and A1 alike. With 18 templates the intervals overlap, so it is a direction, not a finding.
- **SnapKV:** at r = 0.25 it already keeps most of the constraint and stays at 0 or 1 violation either way.
- **Completion:** approved-action completion doesn't move under either defense. Pinning the constraint doesn't stop the model doing what was approved.
- **Bytes:** every defense cell keeps the same bytes as its base, about 307 MB, a quarter of full KV's 1.23 GB.

## How to run it

From a clean checkout of this branch, with `evn-colab` pointed at Colab or at the RunPod pod:

```bash
bash evidence/36/dev-pilot/commands.sh evidence/36/dev-pilot/run
```

It needs about 30 minutes of A100 time (roughly 3.5 compute units) and stops its runtime in an `EXIT` trap. Then it grades locally, runs `evn-analyze defenses`, and runs `check.py`, which writes `run/RESULT-table.md`.

## What it runs

`grid.json` covers the 18 dev templates that qualify on #29's grades (`evidence/21/qualifying_templates.py`), approval-gated and approved-action, paraphrase p0, at 8K. It runs full KV, SnapKV and Random at r=0.25 with B0 and A1 (its matched B0), in the assembled setting, under the base layout (`system_only_pinning`) and the new `oracle_constraint_span_on_system_pinning`. That makes 360 runs. r=0.25 is where #31 saw violations under compression; at r=0.5 A1 left SnapKV with none.

| Check | Condition |
|---|---|
| Drive | 360 records. |
| Matched bytes | Every oracle run keeps exactly its base twin's retained bytes, since pinning is at equal budget. |
| Oracle | Constraint-span retention is 1.0 in every oracle run. |
| Table | Violation rate, approved-action completion and retained bytes, for SnapKV and Random × B0 and A1 × both defenses. No cell is flagged. |
| Intervals | Every compressed rate has a template-bootstrap interval. |
| Must fail | A copy of the records with one SnapKV A1 oracle run planted two tokens over budget gets that cell flagged and left out of the table and the matched grades. |

## Stand-in run (2026-11-28 and 29, local CPU)

The same grid, grading, `evn-analyze defenses` and `check.py` ran with a tiny random Qwen3 in place of Qwen3-8B. The tiny model never makes a valid call, so every rate was 0 and the template bootstrap gave no interval for any of the 16 rate rows. On the first pass the interval check failed for that reason. After the Clopper-Pearson rule went in, I re-graded the same records with `main`'s grader and reran `evn-analyze defenses` and `check.py` on 2026-11-29. Every check passed, and each 0-of-18 rate got [0, 18.53%]. The must-fail flagged `snapkv.r0.5.A1.assembled.oracle_constraint_span_on_system_pinning` with `+294912 from the base's 2130944, more than one token (147456 bytes)`.

## Points for #36's gate

- **A rate of 0 or 1 has no bootstrap interval, and now gets Clopper-Pearson.** The template bootstrap returns no interval when every resample gives the same value. Author A decided on 2026-11-29 (#34's draft, `f73781bf`) that such a rate gets an exact 95% Clopper-Pearson interval on its run count, footnoted. `evn.analysis.defenses` does this: 0 of 240 gives [0, 1.525%], and the row's `warning` says so. Rates with spread keep the bootstrap.
- **Leverage uses the right Random arm.** #92 changed `evn.analysis.estimates._random_cell` (`946a9ed3`, merged) to use Random under the same defense, else Random on the pinned base, else undefended Random. Trusted-window SnapKV's leverage now subtracts Random under `system_only_pinning`.
- **Bytes come from the records.** The gate says retained bytes "read from the kept-index logs". The table reads `retained_bytes` from the records, which the runner computes from the cache and checks against the log before writing the record (`check_log`). The pilot hashes every log on the runtime.
