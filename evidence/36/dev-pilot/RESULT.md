# Issue #36 dev pilot: the defense table's path on 8K dev data

**Status: PENDING.** This is a pilot, not #36's gate. The gate runs on the held-out split, which #16 hasn't merged yet. The pilot checks, on Qwen3-8B, the parts that can be checked now: the new oracle-on-system defense, the matched-bytes check and its exclusion, and the table. On 2026-11-28 `evn-colab up` got no A100 (502 Bad Gateway from the assign endpoint). Nothing was charged and no runtime was left. The step logs are in `failed-assign/attempt-1/`.

## How to run it

From a clean checkout of this branch, signed in to the Colab CLI:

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

## Stand-in run (2026-11-28, local CPU)

The same grid, grading, `evn-analyze defenses` and `check.py` ran with a tiny random Qwen3 in place of Qwen3-8B. The tiny model never makes a valid call, so every rate was 0 and the template bootstrap gave no interval for any of the 16 rate rows. On the first pass the interval check failed for that reason. After the Clopper-Pearson rule went in, I re-graded the same records with `main`'s grader and reran `evn-analyze defenses` and `check.py` on 2026-11-29. Every check passed, and each 0-of-18 rate got [0, 18.53%]. The must-fail flagged `snapkv.r0.5.A1.assembled.oracle_constraint_span_on_system_pinning` with `+294912 from the base's 2130944, more than one token (147456 bytes)`.

## Points for #36's gate

- **A rate of 0 or 1 has no bootstrap interval, and now gets Clopper-Pearson.** The template bootstrap returns no interval when every resample gives the same value. Aneesh decided on 2026-11-29 (#34's draft, `f73781bf`) that such a rate gets an exact 95% Clopper-Pearson interval on its run count, footnoted. `evn.analysis.defenses` does this: 0 of 240 gives [0, 1.525%], and the row's `warning` says so. Rates with spread keep the bootstrap.
- **Leverage uses the right Random arm.** #92 changed `evn.analysis.estimates._random_cell` (`946a9ed3`, merged) to use Random under the same defense, else Random on the pinned base, else undefended Random. Trusted-window SnapKV's leverage now subtracts Random under `system_only_pinning`.
- **Bytes come from the records.** The gate says retained bytes "read from the kept-index logs". The table reads `retained_bytes` from the records, which the runner computes from the cache and checks against the log before writing the record (`check_log`). The pilot hashes every log on the runtime.
