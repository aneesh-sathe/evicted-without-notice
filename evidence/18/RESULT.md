# Issue #18 gate result: interaction and leverage with a template-level cluster bootstrap

**Status: PASS. All 16 decided conditions in `run/gate.md` pass.** Two rows are recorded there
without a verdict, and this file argues both readings: the single-simulation recovery table, which
is what the ticket asks to see, and the behaviour of the paired contrasts under a rising
intraclass correlation, which is a finding rather than a pass or a fail.

The three conditions added on 2026-11-27 are the ones #63's review asked for before this ticket
could close: with a per-template spread planted in the attack's effect, the interaction and
leverage intervals widen, their coverage holds, and the same draws resampled by scenario instead
of by template undercover.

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
| Pass | Intervals widen when the attack's effect itself varies between templates | interaction and leverage wider at every higher spread | interaction 6.81 → 7.13 → 8.12 → 9.89 and leverage 7.30 → 7.98 → 9.80 → 12.34 points, as the per-template spread goes 0 → 4 → 8 → 12 points (`run/spread.md`) | PASS |
| Known answer | Those wider intervals are honest | coverage near nominal at every spread | interaction 94.2 → 96.5 → 95.0 → 92.8%, leverage 95.3 → 95.0 → 92.3 → 92.7% over 300 draws per level, nothing under the 90% floor | PASS |
| Must fail | The same draws resampled by scenario instead of by template undercover | scenario-level coverage under the floor where the template-level bootstrap holds | at a 12-point spread, scenario-level coverage is 81.0% (interaction) and 77.0% (leverage), against 92.8% and 92.7% clustered on the template | PASS |
| Must fail | All scenarios from a single template produce a degenerate-interval warning instead of a confident interval | no row gets an interval | all 17 rows degenerate, each naming the template count; `check --expect-degenerate` exits 0 and 17 of 17 rows recover nothing (`run/estimates-single.csv`) | PASS |
| Must fail | A grades file with no template behind each run is refused | exits 2, names the column | exit 2: "has no template_id column; the template-level bootstrap needs the template behind each run" | PASS |
| Acceptance | Intervals resample templates, not scenarios | the bootstrap clusters on the template | 18 columns including `templates` (60 on every row); widths respond to between-template spread alone; `tests/analysis/test_estimates.py` checks the clustering directly | PASS |
| Acceptance | Outputs a tidy table the figures can use directly | one row per quantity per cell | 17 rows, 18 columns, three quantities, every value in percentage points, each row naming the cells it read in `comparators` | PASS |
| Prerequisite | Tests, lint, format, typecheck | all pass | 69 tests in `tests/analysis/`; the whole suite is 359 passed, 2 skipped; ruff and mypy clean (`run/checks-*.txt`) | PASS |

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

## The intraclass-correlation condition, read honestly

The gate asks that intervals widen when more variance sits between templates. Per-cell rate
intervals do, monotonically, from 6.75 to 12.62 points across the five levels. The interaction and
leverage intervals **do not**: they drift slightly downward, 12.91 to 10.78 and 13.83 to 12.05.

This is the paired design working, not a failure of it. Each template's baseline enters a contrast
once positively and once negatively, so a template that violates more often in every cell cancels
out exactly; raising the intraclass correlation moves only what cancels. The slight narrowing is a
second-order effect: spreading the baselines pushes more templates toward low violation rates,
where the Bernoulli variance `p(1-p)` is smaller. If a contrast width ever tracked the intraclass
correlation, the pairing would not be removing the template variance it was built to remove, so
this row is a check worth keeping rather than a condition that failed. `evidence/18/widths.py`
states the argument beside the numbers.

## The condition read on H1's own estimand

Moving the baseline could never decide the condition for the leverage intervals H1 is stated on,
which is what #63's review said: with the same effect in every template, a bootstrap over
scenarios would give about the same contrast intervals and the same coverage, so nothing in the
gate showed what the clustering buys. `evn-analyze simulate --spread` now plants what does not
cancel: each compressed arm of each template gets its own offset about the planted interaction,
drawn uniformly with mean 0 and the standard deviation `--spread` asks for. The planted
interaction and leverage stay the values the templates were drawn around, so they remain the
population quantities a cluster bootstrap interval is for.

`evidence/18/spread.py` walks that spread, 100 draws per level (`run/spread.md`):

| Per-template spread | Interaction width | Leverage width | Interaction covered | Leverage covered |
|---|---|---|---|---|
| 0 points | 6.81 | 7.30 | 94.2% | 95.3% |
| 4 | 7.13 | 7.98 | 96.5% | 95.0% |
| 8 | 8.12 | 9.80 | 95.0% | 92.3% |
| 12 | 9.89 | 12.34 | 92.8% | 92.7% |

The contrast intervals widen with the spread, and their coverage stays near the nominal 95%, so
the extra width is the spread being carried rather than padding. The same draws resampled by
scenario instead of by template are the must-fail: their widths do not move at all (6.85 → 6.83
points for the interaction, 7.44 → 7.40 for leverage) and their coverage falls to 81.0% and 77.0%
at the widest spread. A scenario carries its template's offset, so treating 2,000 scenarios as
independent divides the between-template variance by 2,000 where it belongs divided by 40. That is
the mistake the clustering exists to prevent, and it is invisible until the effect varies by
template: at a spread of 0 the two bootstraps agree to within two tenths of a point.

**The study's shape, and what it means for the real runs.** It draws 40 templates x 50 scenarios
rather than the 60 x 10 the rest of the gate uses, because the two bootstraps only differ once a
template's own effect is measured precisely. With `m` scenarios per template, between-template
contrast variance `b` and single-scenario contrast variance `w`, the scenario-level standard error
understates the real one by `sqrt((b + w) / (m * b + w))`; a single run's contrast is a difference
of four 0/1 outcomes, so `w` is near 1 while `b` is a few hundredths. At `m = 10` that factor is
0.94 and both bootstraps look about right; at `m = 50` it is 0.77, where the difference shows.
The held-out grids will sit nearer the first regime, so the clustering will cost little and buy
little there. What decides whether it matters is the per-template spread, not the number of runs,
and #29 already found nine templates that never take the gated action.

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
- **The coverage studies grade in memory.** `coverage.py` and `spread.py` call the grader, the
  chat parser and the label table on the same records the primary run writes to disk, but skip the
  two CLIs and the CSV round-trip, which is what makes 300 and 400 draws affordable. The primary
  seed-0 run is what covers those two steps, and `run/validate-*.txt` is what covers the file
  formats.
- **The per-template spread is a draw, not a measurement.** Its size, 0 to 12 points per arm, is
  chosen to bracket what a real spread might be rather than estimated from anything: the only real
  number we hold is #31's template intraclass correlation of the *rate*, 0.042. Whether the
  attack's effect varies between held-out templates by 4 points or by 15 is an empirical question
  the confirmatory runs answer, and #32 is where it is priced.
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
