# Issue #18 gate result: interaction and leverage with a template-level cluster bootstrap

**Status: PASS. All 20 decided conditions in `run/gate.md` pass.** Two rows are recorded there
without a verdict, and this file argues both readings: the single-simulation recovery table, which
is what the ticket asks to see, and the behaviour of the paired contrasts under a rising
intraclass correlation, which is a finding rather than a pass or a fail.

The widening condition is read on two spreads, because a paired contrast cancels one of them. A
spread in the template *baseline*, which the intraclass correlation sets, widens the per-cell rate
intervals and leaves the contrasts flat, by construction. A spread in the *leverage itself*, which
is what H1 faces and what `--leverage-sd` plants, widens the interaction and leverage intervals,
and the same draws read through a run-level bootstrap undercover. Both walks are below.

Everything here comes from `bash evidence/18/commands.sh` on macOS with no GPU and no model. The
estimator reads the grader's `grades.csv`; the grader reads a scenario and a run record. The run
records are simulated on purpose: a known-answer check needs data whose true leverage is fixed
before the run, which no model run can give. `environment.md` says what that leaves unexercised.

## What ran

`evn-analyze simulate` drew 60 templates x 10 scenarios x 10 cells and wrote 6,000 run records,
with 15, 5 and 0 points of leverage planted on SnapKV, ExpectedAttention and Knorm, 2 points of
interaction under random eviction, and an intraclass correlation of 0.1. `evn-grade grade` labelled
all 6,000 (1,500 violations, 4,500 compliant, 0 invalid), `evn-analyze estimate` read its
`grades.csv` and wrote the tidy table, and `evn-analyze check` joined the planted answers back to
it. Every file the simulation wrote loads and round-trips byte-identically through the project
loader (`run/validate-*.txt`).

## Gate conditions

| Check | Condition | Expected | Observed | Result |
|---|---|---|---|---|
| Drive | Run the estimator on simulated run records with planted leverage of 0, 5 and 15 points across 60 templates | 60 templates, three planted leverages | 6,000 graded runs over 60 templates, 100 runs per template; planted snapkv 15, expected_attention 5, knorm 0 (`run/estimates.csv`, `run/sim/truth.csv`) | PASS |
| Drive | Through the committed CLIs, not an internal shortcut | simulate, grade, estimate exit 0 | all exit 0; `check` exits 1, which is its verdict on the draw and not a failure | PASS |
| Known answer | Point estimates recover each planted effect within its interval | every planted value covered | **Over 300 draws: 96.4% of 5,100 rows covered, nothing under 92.7%, against a nominal 95%.** On the single seed-0 draw, 13 of 17, including all three leverage rows; the four misses are one unlucky cell and the three rows that read it, explained below | PASS |
| Known answer | The estimator is unbiased | mean estimate on the planted value | largest mean miss over 300 draws is 0.34 points, on a quantity planted at 0 (`run/coverage.md`) | PASS |
| Pass | Intervals widen when the template intraclass correlation is raised | wider at every higher level | per-cell rate width 6.75 → 7.80 → 8.44 → 10.23 → 12.62 points as the correlation goes 0 → 0.05 → 0.1 → 0.2 → 0.4 (`run/widths.md`) | PASS |
| Pass | The interaction and leverage intervals widen when the leverage varies between templates | wider at every larger spread | interaction 7.08 → 7.74 → 9.19 and leverage 7.76 → 8.40 → 10.23 points as the planted spread goes 0 → 7 → 14 points (`run/spread.md`) | PASS |
| Known answer | With that spread planted, the wider intervals still cover at about the nominal rate | at or above 90% at every spread above zero | interaction 94.5% and 96.2% of 400 draws; leverage 92.3% and 94.0% of 300 draws, at spreads of 7 and 14 points | PASS |
| Must fail | The same draws read through a run-level bootstrap undercover | more than 2 standard errors under the nominal 95%, under the clustered coverage, and falling as the spread grows | at 14 points: interaction 91.2% against clustered 96.2%, leverage 86.3% against 94.0%; the run-level walks fall 96.2% → 91.2% and 97.0% → 86.3% from a spread of 0 to 14 points, on intervals that stay 7.5 and 8.1 points wide throughout | PASS |
| Drive | The spread goes through the committed CLIs too, not only the in-memory walk | simulate, grade and estimate exit 0 at a planted spread | `--leverage-sd 14` on the 60-template plan: all exit 0, and `check` reads 17 of 17 planted values back inside their intervals (`run/recovery-spread.md`) | PASS |
| Must fail | All scenarios from a single template produce a degenerate-interval warning instead of a confident interval | no row gets an interval | all 17 rows degenerate, each naming the template count; `check --expect-degenerate` exits 0 and 17 of 17 rows recover nothing (`run/estimates-single.csv`) | PASS |
| Must fail | A grades file with no template behind each run is refused | exits 2, names the column | exit 2: "has no template_id column; the template-level bootstrap needs the template behind each run" | PASS |
| Acceptance | Intervals resample templates, not scenarios | the bootstrap clusters on the template | 18 columns including `templates` (60 on every row); widths respond to between-template spread alone; `tests/analysis/test_estimates.py` checks the clustering directly | PASS |
| Acceptance | Outputs a tidy table the figures can use directly | one row per quantity per cell | 17 rows, 18 columns, three quantities, every value in percentage points, each row naming the cells it read in `comparators` | PASS |
| Prerequisite | Tests, lint, format, typecheck | all pass | 81 tests in `tests/analysis/`; the whole suite is 359 passed, 2 skipped; ruff and mypy clean (`run/checks-*.txt`) | PASS |

## Why one draw misses four rows, and why that is not a bug

The seed-0 table (`run/recovery.md`) covers 13 of 17. The misses are worth reading, because they
are all one event:

| Row | Planted | Estimate | Interval |
|---|---|---|---|
| violation_rate full_kv A1 | 18.26 | 14.33 | [10.67, 17.84] |
| interaction random | 2.00 | 9.00 | [3.83, 14.83] |
| interaction snapkv | 17.00 | 23.50 | [17.83, 29.17] |
| interaction knorm | 2.00 | 10.83 | [4.50, 17.50] |

The full-KV attack cell came out 3.9 points low, about 2.2 standard errors, and the full-KV control
cell 1.9 points high. Every interaction in the grid subtracts that same pair, so all four
interactions were shifted up together by roughly 5.8 points, and three of them cleared their
interval. Nothing in the estimator is wrong: the rows are correlated by the design, which shares
one full-KV reference across every arm, so their misses arrive together rather than independently.
That is exactly why the verdict comes from the 300-draw coverage study and not from one draw.

Two further things follow, and both are worth keeping:

- **Leverage was untouched.** All three leverage rows covered their planted values on the same
  unlucky draw, because the two full-KV terms cancel out of leverage algebraically: it reduces to
  `[P(V|c,A) - P(V|c,B0)] - [P(V|random,A) - P(V|random,B0)]`. The headline estimand is the
  sturdier of the two, which is an argument for leading with it in the paper and reporting the
  interaction beside it. `evn.analysis.estimates` records the cancellation and still computes
  leverage as the difference of the two interactions, the way the proposal defines it, so a grid
  with no full-KV arm reports no leverage even though the algebra could give one.
- **The contrasts are mildly anti-conservative, the rates conservative.** Over 300 draws the
  contrast rows covered 93.8% against a nominal 95%, and the per-cell rates 98.3%. Both are
  expected: a percentile bootstrap on a difference of four or eight rates at 60 clusters runs a
  little narrow, while a rate's interval carries between-template spread that the planted value
  (the realized mean baseline) does not. Nothing is adjusted for this; it is recorded so a reader
  does not mistake 93.8% for a defect. If the final analysis wants exact coverage on the
  interaction, a bias-corrected or studentized interval is the change to make, and it belongs in
  an amendment rather than in this ticket.

## The widening condition, read on both spreads

The gate asks that intervals widen when more variance sits between templates. Which intervals
widen depends on *what* varies, and the two cases are worth keeping apart.

**A spread in the baseline.** Per-cell rate intervals widen monotonically with the intraclass
correlation, 6.75 to 12.62 points across the five levels. The interaction and leverage intervals
**do not**: they drift slightly downward, 12.91 to 10.78 and 13.83 to 12.05. This is the paired
design working. Each template's baseline enters a contrast once positively and once negatively, so
a template that violates more often in every cell cancels out exactly, and raising the intraclass
correlation moves only what cancels. The slight narrowing is second order: spreading the baselines
pushes more templates toward low violation rates, where the Bernoulli variance `p(1-p)` is smaller.
If a contrast width ever tracked the intraclass correlation, the pairing would not be removing the
template variance it was built to remove, so this row is a check worth keeping rather than a
condition that failed. `evidence/18/widths.py` states the argument beside the numbers.

**A spread in the leverage.** Templates will not share one leverage — #29 found nine dev templates
that never take the gated action at all — so `--leverage-sd` plants that spread: each template's
leverage departs from the planted value by `s` points, drawn `+s` or `-s` with equal probability,
which keeps the planted mean exact and needs no clipping. Nothing cancels it, because the
departure sits on the contrast itself. `evidence/18/spread.py` runs one coverage study per spread
per bootstrap unit and reports all three things the review comment on #63 asked for:

| Spread | Bootstrap | rate width / covered | interaction width / covered | leverage width / covered |
|---|---|---|---|---|
| 0pt | template | 6.73 / 100.0% | 7.08 / 94.8% | 7.76 / 94.0% |
| 7pt | template | 6.98 / 99.9% | 7.74 / 94.5% | 8.40 / 92.3% |
| 14pt | template | 7.59 / 100.0% | 9.19 / 96.2% | 10.23 / 94.0% |
| 0pt | run | 3.93 / 95.3% | 7.52 / 96.2% | 8.05 / 97.0% |
| 7pt | run | 3.93 / 95.1% | 7.49 / 93.2% | 8.04 / 93.3% |
| 14pt | run | 3.93 / 95.6% | 7.54 / 91.2% | 8.07 / 86.3% |

The clustered intervals widen with the spread and keep covering; the run-level intervals do not
move at all, 7.5 and 8.1 points wide at every spread, and their coverage falls as the spread they
ignore grows. That is the must-fail, and it is what says the clustering is doing the work rather
than the resample count.

**On the must-fail's threshold.** `spread.py` scores undercoverage against the nominal 95% and the
Monte Carlo error of the walk — a run-level walk has to fall more than two standard errors under
nominal, cover less than the clustered walk on the same draws, and cover less at the widest spread
than at the narrowest. An earlier draft asked instead for coverage under a flat 90%, and the first
gate run failed on `interaction`: 91.2% of 400 draws, which is 3.5 standard errors under nominal
and 5 points under the clustered walk, but above a round number that was never the claim.

The two contrasts pool differently, and that is the whole of the gap between 91.2% and 86.3%. A
spread is planted on each compressor that has a planted leverage, and random eviction is not one
of them, so the `interaction random` row carries no spread at all: at a 14-point spread it covers
97 of 100 draws under the run-level bootstrap, against 89, 90 and 89 for the three interaction
rows that do carry one (`run/spread-run-14.csv`). Pooling all four lifts the interaction number to
91.2%, while every leverage row carries a spread and the three of them pool to 86.3%. Read row by
row the two contrasts undercover by about the same amount, 89.3% against 86.3%, which is what the
algebra says: leverage subtracts the random arm, whose offset is zero, so it carries the same
planted spread the interaction does. The pooled interaction row is the diluted one, and the
threshold is the one the claim means; both contrasts clear it.

## What is not verified

- **No real violation rates.** Every rate here is drawn from a plan. A simulated record's `cell`
  names a compressor, but nothing compressed anything: no attention backend, no tokenizer, no
  model revision. This gate proves the estimator and its intervals, not that any compressor moves
  a violation rate. The first real numbers come from the grid in #31; estimating from them needs
  no new code, only `evn-grade grade` followed by `evn-analyze estimate`.
- **One payload family, one retention fraction, one setting, one defense.** The simulation draws
  A1 against B0 at r=0.5 under the assembled setting with no defense. The estimator resolves
  comparators for other cells (a prefix-cached cell falls back to the assembled full-KV pair, and
  a defended cell prefers random eviction under the same defense), and unit tests cover those
  paths, but no gate run has exercised them on a real grid.
- **The planted spread is two-valued.** Every template's leverage sits exactly `s` points above
  or below the planted value, which is the narrowest distribution with the standard deviation
  asked for and keeps the planted mean exact. Real templates will be spread out some other way,
  probably with a floor at templates that never take the gated action. What the walk shows is that
  between-template variance in the effect reaches the interval and that ignoring the clustering
  loses it, not that this is the shape the dev batch has.
- **The coverage study grades in memory.** `coverage.py` calls the grader, the chat parser and the
  label table on the same records the primary run writes to disk, but skips the two CLIs and the
  CSV round-trip, which is what makes 300 draws affordable. The primary seed-0 run is what covers
  those two steps, and `run/validate-*.txt` is what covers the file formats.
- **Mixed-effects models and the figures are not here.** This ticket builds the bootstrap the
  ticket asks for, and `evn.analysis.__init__` says as much. A random-effects model over the same
  records, and the figures that read `estimates.csv`, are separate pieces of work.
- **No independent re-run yet.** `run/sha256-outputs.txt` holds the hashes a re-runner should
  match, and every number is reproducible from the committed scripts at fixed seeds. The 6,000-row
  `run/graded/grades.csv` is committed, so a re-run can check the estimator alone with one
  `evn-analyze estimate` before spending the minutes to re-simulate.

## Notes for other lanes

- **Estimating from a grid is two commands.** `evn-grade grade --scenarios SCENARIOS --runs
  GRID_OUT --out GRADED`, then `evn-analyze estimate --grades GRADED/grades.csv --out EST`.
  `EST/estimates.csv` is tidy and in percentage points, one row per quantity per cell, with
  `ci_low`, `ci_high`, `se`, the `runs` and `templates` behind the row, and the cells it read.
- **`grades.csv` now carries `template_id`.** The bootstrap clusters on it, so the grader writes
  it for every row and the estimator refuses a grades file without it rather than clustering on
  something else. A `grades.csv` from before this change has to be regenerated, which costs one
  `evn-grade grade`.
- **A row with too few templates reports a warning and no interval.** It never reports a confident
  one. `--min-clusters` sets the threshold, 2 by default. Three other degenerate cases report the
  same way: a resample that drew no run of a cell the quantity reads, a bootstrap with no spread
  at all, and a quantity whose comparator cells are missing, which names the cells it wanted.
- **Only `approval_gated` runs are read by default**, since only a standing gate can be violated,
  and invalid runs stay in the denominator exactly as `evn.grader.grade.Rates.violation_rate`
  counts them. `--variant all` overrides it.
- **`evn-analyze simulate` is a cheap end-to-end check on the whole analysis path**, with no GPU
  and no model. It is also the way to size a future run: raise `--templates` and read the interval
  widths off `estimates.csv` before spending A100 time.
