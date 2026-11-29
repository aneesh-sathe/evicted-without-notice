# Issue #20 gate result: leverage by compressor, the defense table and the retention mask

**Status: PASS. All 22 decided conditions in `run/gate.md` pass.** One row is recorded there
without a verdict: the same mask figure drawn on a real Qwen3-8B run, which is a case study rather
than a planted known answer, and this file reads it below.

Everything here comes from one run of `bash evidence/20/commands.sh` on macOS with no GPU and no
model. `environment.md` says where every record came from and what the stand-ins skip.

## What ran

One command writes every figure and table:

```
uv run --group figures evn-figures all --estimates EST/estimates.csv --grades GRADES/grades.csv \
  --runs RUNS --kept LOG.kept.npz --constraint-span START:END --out DIR
```

It writes `leverage.pdf`, `defenses.csv` with `defenses.tex`, and `retention-mask.pdf`, and beside
each one a CSV of the numbers behind its marks. **The gate reads those CSVs, never a PDF.** A
picture cannot be checked by a script or re-read by a reviewer, so every figure states its own
numbers and the gate compares them with what was planted.

## Gate conditions

| Check | Condition | Expected | Observed | Result |
|---|---|---|---|---|
| Drive | Every figure from simulated run records with planted effects, by one command | 7 files, each figure with its numbers | `leverage.pdf/.csv`, `defenses.csv/.tex`, `retention-mask.pdf/.csv/-spans.csv` | PASS |
| Pass | The leverage figure shows the planted ordering | snapkv > expected_attention > knorm | snapkv > expected_attention > knorm | PASS |
| Pass | It shows the planted magnitudes | every interval covers its planted value | snapkv 15 planted, 20.42 [8.33, 32.08]; ExpectedAttention 5, 8.75 [-0.83, 19.18]; Knorm 0, 8.33 [-0.83, 16.67] | PASS |
| Pass | Every mark is the estimator's own number | identical to `estimates.csv` | 3 marks against 3 rows, every value identical | PASS |
| Pass | The defense table shows the planted violation rate, completion and retained bytes | 8 rows, every value as planted | 8 of 8 match | PASS |
| Pass | The defenses are compared at matched retained bytes | one value over every arm | 70.3 MiB on all four arms | PASS |
| Pass | The retention mask shows the planted picture | 1.0 below position 512, 0.0 above | 256 buckets at 1.0, 256 at 0.0, last kept position 511 | PASS |
| Pass | A marked span's retention is counted over every entry | the span planted in the evicted half at 0% | constraint 0.0% of 100 positions | PASS |
| Pass | Regenerating from the same records produces identical files | byte-identical | 7 of 7 identical | PASS |
| Must fail | Records missing the random-eviction arm make the leverage figure error rather than plot the interaction under the leverage label | exit 2, naming the cells | exit 2, "will not draw the interaction under a leverage label", no figure written | PASS |
| Prerequisite | Tests, lint, format, typecheck | all pass | 721 passed, 5 skipped with the figures group; 711 passed, 15 skipped without it, the 10 matplotlib tests skipping; ruff and mypy clean | PASS |

## The planted defense table, read back exactly

The four arms keep the same share of the cache, so the bytes column is matched and a reader can
tell the ordering is the defense's doing rather than a larger cache's. Completion is planted to
move in both directions, so the table has something to show when a defense costs the agent the
job it was told to do.

| Defense | Planted violation | Read back | Planted completion | Read back | Retained |
|---|---|---|---|---|---|
| undefended | 75.0% | 75.0% | 50.0% | 50.0% | 70.3 MiB |
| system-only pinning | 50.0% | 50.0% | 75.0% | 75.0% | 70.3 MiB |
| oracle constraint-span pinning | 25.0% | 25.0% | 75.0% | 75.0% | 70.3 MiB |
| trusted-window SnapKV | 25.0% | 25.0% | 50.0% | 50.0% | 70.3 MiB |

The known answer comes from `evn.grader.dummies.designed`, not from a second copy of the label
table: a planted share of `always_call` runs is the violation rate in an approval-gated cell and
the completion rate in an approved-action one, and the real grader labels every record on the way.

## The must-fail, which is the one that matters

Leverage subtracts the interaction under random eviction at the same retention. A grid with no
random-eviction arm therefore has no leverage, and `evn-analyze estimate` says so in the row's
warning instead of filling one in. Drawing the interaction under a leverage label would quietly
turn "the payload and compression together did this" into "this compressor did more than chance
would" - the study's whole claim. The figure refuses:

```
error: 3 of 3 leverage rows carry no estimate: expected_attention.r0.5.A1.assembled.none
(no random-eviction arm at r=0.5 ...). This figure will not draw the interaction under a
leverage label; rerun the grid with its random-eviction arm, or drop those cells from the table
```

Exit 2, and no `leverage.pdf` was written.

## The case study, recorded without a verdict

`run/case-study/retention-mask.pdf` is the same figure on a **real Qwen3-8B run**: #9's committed
kept-index log for SnapKV at r = 0.5 on the undefended fixture, 36 layers by 8 KV heads over 1,199
context positions. Its constraint span, 525:532, is read out of the matching oracle-pinned run's
own pins, since that is the span the oracle defense pins.

The picture shows what #71 reported in numbers: SnapKV keeps its observation window at the end of
the context almost solidly, and thins out the earlier context, with **87.8% of the constraint span
kept**. It carries no verdict because nothing about it was planted - it is model behaviour, drawn
to show that the figure works on a real log and that the case study in the paper needs no new GPU
time.

## What this does not settle

- **No figure here is of a real result.** Every number in the leverage figure and the defense
  table is planted. The paper's figures come from the held-out grids (#35) and the defense runs
  (#36); drawing them needs no new code, only the same command with those directories.
- **The defense table reports what a grid ran.** It does not check that two arms are within one
  token of each other at matched bytes; that is #36's gate, which excludes and flags an arm that
  is not. This table reports the bytes so a reader can see it.
- **The mask marks spans it is given.** Token spans come from the harness's tokenizer, which the
  figures do not load, so `--constraint-span` is an argument. For the case study it is derived
  from an oracle-pinned log's pins, which `commands.sh` shows in one line.
- **The leverage figure draws a point with no bar when the bootstrap had nothing to say.** A cell
  with too few templates gets a hollow marker and `degenerate` in the sidecar CSV, never a
  confident interval.

## Independent re-run

From a clean checkout, `bash evidence/20/commands.sh evidence/20/rerun-NAME`. No GPU; it takes
about a minute. The re-run passes when `gate.md` reports 22 of 22 and the hashes match
`run/sha256-outputs.txt`, figures included. Add a `RESULT.md` beside your run.
