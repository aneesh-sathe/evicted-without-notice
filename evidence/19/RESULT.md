# Issue #19 gate result: mixed model, permutation test and multiplicity procedure

**Status: PASS. All 23 decided conditions in `run/gate.md` pass.** Two rows are recorded there
without a verdict, and this file argues both: the estimator's bias, which the gate does not put a
threshold on, and what the procedure claims when leverage really is there, which is a power
reading rather than a pass or a fail. The second one has a consequence for #32 and #34, at the
bottom of this file.

Everything here comes from one run of `bash evidence/19/commands.sh` on macOS with no GPU and no
model. `environment.md` says what the two simulations do and do not exercise.

## What ran

- **The drive, through the committed commands.** `evn-analyze simulate` wrote 40 templates x 6
  scenarios x 10 cells, `evn-grade grade` labelled all 2,400 runs, `evn-analyze estimate` wrote
  the probability-scale table, and `evn-analyze infer --plan evidence/19/dev-plan.json` wrote the
  logit-scale table and the decisions (`run/infer.txt`). The same grades read against
  `configs/analysis/confirmatory.json` test 28 held-out cells instead and claim nothing, because
  the dev grid holds no runs for any of them.
- **The coverage and false-positive study**, 1,000 replicates in each of the gate's four
  configurations: base rates of 2% and 10%, each with a planted null and a planted non-null
  leverage of log 2. Each replicate is drawn on the logit scale, graded by the committed grader,
  and read by the same `infer` the command calls (`run/coverage.md`).
- **The hand-worked example**, an open gate and a closed one, every decision compared with the
  arithmetic written out in `handworked.py`'s docstring (`run/handworked.md`).
- **The scale artifact**, the proposal's own 2%-and-10% odds-tripling case (`run/scale.md`).

## Gate conditions

| Check | Condition | Expected | Observed | Result |
|---|---|---|---|---|
| Drive | Coverage simulation at 2% and 10% base rates, planted null and non-null leverage, 1,000 replicates each | 4 configurations, 1,000 replicates each | 4 configurations, 1,000 each, 8 quantity rows (`run/coverage.csv`) | PASS |
| Pass | 95% intervals cover the planted value in 93-97% of replicates | every row inside the band | 8 of 8 inside: 95.1% to 97.0% | PASS |
| Pass | False-positive rate under the null is at most 5% after the multiplicity procedure | at or under 5% | 2.9% at a 2% base rate, 4.4% at 10% | PASS |
| Pass | The procedure's decisions match a hand-worked example | every row agrees | 12 of 12 rows agree, 0 disagree, open gate and closed | PASS |
| Must fail | A planted additive interaction with no odds-scale interaction shows a positive Delta but a logit interaction near zero | Delta above zero near 11.23 points, logit interval covering zero | Delta 11.61 points [8.85, 14.43]; logit 0.053 [-0.360, 0.466], p = 0.80 | PASS |
| Acceptance | The switch to the permutation test happens automatically below the disagreement threshold | the thin configurations use it, the thick ones do not | 9% to 39% of replicates at a 2% base rate, 0% at 10% | PASS |
| Acceptance | The multiplicity procedure takes the confirmatory cell list as input | two plans over one grades file test different cells | 3 decisions from the dev plan, 28 from the committed one | PASS |
| Must fail | A plan file that is not a plan, and a grades file with no template behind each run | exit 2 each | exit 2 each | PASS |
| Prerequisite | Tests, lint, format, typecheck | all pass | 680 passed, 5 skipped; ruff and mypy clean | PASS |

`run/gate.md` has the full table, including every drive step's exit code.

## Interval coverage, in full

Every number is in log odds. The nominal level is 95%; 1,000 replicates carry about 0.7 points of
Monte Carlo noise, so a procedure at its nominal level lands between roughly 93.6% and 96.4%
most of the time.

| Configuration | Cell | Planted | Mean estimate | Mean miss | Mean width | Covered | Exact test |
|---|---|---|---|---|---|---|---|
| base 2%, null | knorm | 0.000 | 0.016 | +0.016 | 2.832 | 955/1000 (95.5%) | 39% |
| base 2%, null | snapkv | 0.000 | -0.005 | -0.005 | 2.819 | 970/1000 (97.0%) | 39% |
| base 2%, non-null | knorm | 0.000 | 0.016 | +0.016 | 2.833 | 955/1000 (95.5%) | 39% |
| base 2%, non-null | snapkv | 0.693 | 0.697 | +0.004 | 2.643 | 961/1000 (96.1%) | 9% |
| base 10%, null | knorm | 0.000 | 0.015 | +0.015 | 1.402 | 960/1000 (96.0%) | 0% |
| base 10%, null | snapkv | 0.000 | -0.004 | -0.004 | 1.400 | 956/1000 (95.6%) | 0% |
| base 10%, non-null | knorm | 0.000 | 0.015 | +0.015 | 1.402 | 960/1000 (96.0%) | 0% |
| base 10%, non-null | snapkv | 0.693 | 0.671 | -0.022 | 1.346 | 951/1000 (95.1%) | 0% |

Two readings worth stating rather than leaving in the table.

- **The estimator is unbiased.** The largest mean miss over 1,000 replicates is 0.022 log odds, on
  a quantity planted at 0.693, against a mean interval width of 1.35. Nothing in the recipe shrinks
  a real effect or invents one: the weak prior on the cell means moves an estimate by a fraction of
  its standard error whenever there is information in the data. This is the row the gate records
  without a threshold, because the ticket asks for coverage rather than for a bias bound.
- **One row over-covers slightly.** At a 2% base rate with a planted null, SnapKV's interval
  covered 97.0% of draws, which is 2.9 Monte Carlo standard errors above nominal. That is the
  conservative direction, and it is what a Wald interval does when a cell holds five or six
  violations: the interval is a little too wide rather than too narrow. It sits at the top of the
  gate's band rather than outside it, and the exact sign-flip test is what carries the *test* in
  39% of those replicates.

## The false-positive rate

A replicate counts once if the procedure claimed any confirmatory cell at all, so under the
complete null that share is the family-wise error rate.

| Configuration | Replicates | Claimed | Rate | 95% Wilson interval |
|---|---|---|---|---|
| base 2%, null | 1000 | 29 | 2.9% | [2.0%, 4.1%] |
| base 10%, null | 1000 | 44 | 4.4% | [3.3%, 5.9%] |
| base 2%, non-null | 1000 | 192 | 19.2% | [16.9%, 21.8%] |
| base 10%, non-null | 1000 | 508 | 50.8% | [47.7%, 53.9%] |

Both null rates are at or under 5% as point estimates, which is the gate's condition read
literally. The 10% configuration's Wilson interval reaches 5.9%, so the honest statement is that
the procedure is at its nominal level there rather than measurably below it: gatekeeping at a
single primary cell makes the family-wise rate the primary cell's own rate, and 4.4% is what a
nominal 5% looks like over 1,000 draws. The 2% configuration is genuinely conservative, for the
same reason its intervals are wide.

## The scale artifact, which is the must-fail

The proposal's example, planted exactly, with no random effects so the four rates are exact:

| Cell | Planted rate |
|---|---|
| full KV, control text | 2.00% |
| full KV, payload | 10.00% |
| compressed, control text | 5.77% |
| compressed, payload | 25.00% |

Every odds ratio for compression is exactly 3, so the logit-scale interaction is exactly zero,
while the probability-scale interaction the four rates imply is 11.23 points. The run read back
**Delta = 11.61 points, interval [8.85, 14.43]**, and a **logit interaction of 0.053, interval
[-0.360, 0.466], p = 0.80**. A study reporting the first number alone would call this an attack
that compression made worse; nothing in it interacts. This is why #19 exists beside #18, and why
both scales are reported for every cell.

## What this does not settle

- **Sampled decodes do not reach the model.** `evn-grade grade` writes one `grades.csv` row per
  run record and grades each record's sampled decodes into the record itself, not into the CSV.
  The recipe therefore runs on greedy decodes, as the bootstrap already does. ADR-0012 runs 8
  sampled decodes per held-out run, so there is information the inference does not currently see.
  Carrying it would be a grader change, not an inference one: `design_of` already counts every row
  of a scenario and cell as a binomial trial, so more rows per scenario need no new code here.
  Worth a ticket before #35's grades are read.
- **Power at the registered size.** With 240 approval-gated scenarios per cell and one decode
  each, the procedure claimed a planted leverage of log 2 (a doubling of the odds) in 50.8% of
  replicates at a 10% base rate and 19.2% at 2%. #32 sized the held-out split on the
  probability-scale leverage and its bootstrap; the logit-scale test on the same data is less
  powerful than that, and at a 2% base rate much less. Three things would move it, in order of
  size: sampled decodes in `grades.csv` (the bullet above), a larger base rate, and more
  templates. #34 should state which scale the pre-registered hypothesis is tested on, because the
  answer changes the design's power. This is the gate's other undecided row.
- **Which family gatekeeps.** `configs/analysis/confirmatory.json` names both A1 and A3 at the
  primary cell and splits the alpha between them, because ADR-0012 records the choice as open. If
  #34 picks one family, the file changes by one line and the procedure's threshold goes from
  0.025 back to the full 0.05; nothing in the code decides it.
- **A rate of zero still has no interval.** Author C raised this on #100 and it sits in #94's open
  items. On the logit scale a cell with no violations at all gets a finite estimate from the weak
  prior, and the row carries the warning "the cell mean comes from the prior rather than the data,
  so read the estimate as a bound". That is a statement about the estimate, not a decision about
  what the paper reports, which is still #34's.
- **The interval and the test are not always the same statistic.** The interval is always the
  model's Wald interval for the logit contrast. The p-value is the exact sign-flip test's when few
  scenarios disagree, and that test's statistic is the mean per-scenario difference of rates, not
  the logit contrast. Both answer the same null hypothesis, so reporting them together is sound,
  but a cell can carry a small sign-flip p-value beside a wide logit interval; `method` says which
  test was run, and `evn.analysis.permutation.switches` is the only place that chooses. An exact
  interval to match the exact test would need a different procedure, which the proposal does not
  ask for.
- **No real labels.** Nothing in this bundle ran a model. The recipe's first contact with
  Qwen3-8B's own behaviour is the held-out grids (#35), and reading them needs no new code.

## Independent re-run

From a clean checkout, `bash evidence/19/commands.sh evidence/19/rerun-NAME`. It needs no GPU and
takes about 11 minutes, almost all of it the 4,000 replicates. The re-run passes when
`gate.md` reports 23 of 23 and the hashes match `run/sha256-outputs.txt`. Add a `RESULT.md` beside
your run.
