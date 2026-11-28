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

The same grid, grading, `evn-analyze defenses` and `check.py` ran with a tiny random Qwen3 in place of Qwen3-8B. Every check passed except intervals. The tiny model never makes a valid call, so every rate was 0 and all 16 rows came out degenerate, as they should. The must-fail flagged `snapkv.r0.5.A1.assembled.oracle_constraint_span_on_system_pinning` with `+294912 from the base's 2130944, more than one token (147456 bytes)`.

## Open points for #36's gate

- **A rate of 0 has no interval.** The template bootstrap returns no interval when every resample gives the same value, by design, and so do the rows of an arm with no violations at all. #31 found A1 under SnapKV at r=0.5 with 0 of 64. #36's gate asks for an interval on every metric, so it needs an interval that works at 0 events. A Wilson or Clopper-Pearson bound on the pooled count is one option. If the pilot shows degenerate rows, that is the reason.
- **Leverage needs the right Random arm.** `evn.analysis.estimates._random_cell` takes Random under the same defense, or else under `none`. Trusted-window SnapKV has no Random arm (the cell rule allows SnapKV only), so its leverage would subtract unpinned Random. Under ADR-0009 it should subtract Random under the pinned base (`system_only_pinning`). #71 showed that unpinned Random inflates leverage. Oracle pinning avoids this when its grid also runs Random under the oracle defense.
- **Bytes come from the records.** The gate says retained bytes "read from the kept-index logs". The table reads `retained_bytes` from the records, which the runner computes from the cache and checks against the log before writing the record (`check_log`). The pilot hashes every log on the runtime.
