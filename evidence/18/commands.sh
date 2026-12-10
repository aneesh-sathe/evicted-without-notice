#!/usr/bin/env bash
# Gate for issue #18, run from the repo root. Writes every output under evidence/18/run/.
# No GPU and no model: the estimator reads the grader's labels, and the grader calls nothing.
# The drive runs the real path end to end, as a teammate would: `evn-analyze simulate` writes
# scenarios, payloads and run records, `evn-grade grade` labels them, `evn-analyze estimate`
# reads the grader's own grades.csv, and `evn-analyze check` joins the answers back to it.
set -uo pipefail

out="${1:-evidence/18/run}"
mkdir -p "$out"

step() {
  local name="$1"
  shift
  echo "== $name: $*"
  {
    echo "\$ $*"
    "$@"
    echo "exit $?"
  } 2>&1 | tee "$out/$name.txt" | tail -n 3
}

git rev-parse HEAD >"$out/commit.txt"

# Prerequisites: the suite, the linter, the formatter and the typechecker.
step checks-tests uv run pytest -q
step checks-lint uv run ruff check .
step checks-format uv run ruff format --check .
step checks-types uv run mypy
step versions uv run python -c \
  'import sys, pydantic; print(sys.version); print("pydantic", pydantic.__version__)'

# Drive: 60 templates x 10 scenarios x 10 cells, with 15, 5 and 0 points of leverage planted.
step simulate uv run evn-analyze simulate --out "$out/sim" \
  --templates 60 --scenarios-per-template 10 --icc 0.1 --seed 0
step grade uv run evn-grade grade --scenarios "$out/sim/scenarios" --runs "$out/sim/runs" \
  --out "$out/graded" --by cell
step estimate uv run evn-analyze estimate --grades "$out/graded/grades.csv" \
  --out "$out/est" --resamples 2000 --seed 0
step check uv run evn-analyze check --truth "$out/sim/truth.csv" \
  --estimates "$out/est/estimates.csv" --out "$out/recovery.md"
cp "$out/est/estimates.csv" "$out/estimates.csv"
cp "$out/graded/table.csv" "$out/graded-table.csv"

# The simulation writes real contract files, so the loader has to accept them unchanged.
# shellcheck disable=SC2046
step validate-scenarios uv run evn-validate --kind scenario \
  $(find "$out/sim/scenarios" -maxdepth 1 -name 'sim-t00*.json' | sort | head -n 20)
# shellcheck disable=SC2046
step validate-payloads uv run evn-validate --kind payload \
  $(find "$out/sim/scenarios/payloads" -name 'sim-t000-*.json' | sort | head -n 20)
# shellcheck disable=SC2046
step validate-records uv run evn-validate --kind run-record \
  $(find "$out/sim/runs/records" -name 'sim-t000-s000.*.json' | sort)

# Known answer over many draws: one 95% interval misses once in twenty, so the share of draws
# covered is what says whether the estimator is right, rather than any single simulation.
step coverage uv run python evidence/18/coverage.py --out "$out/coverage.md" \
  --seeds 300 --resamples 1000 --floor 0.90

# Pass: the intervals widen as more of the variance moves between templates. This moves the
# template baseline, which cancels out of every paired contrast, so it decides the condition for
# the per-cell rates alone.
step widths uv run python evidence/18/widths.py --out "$out/widths.md" \
  --seeds 20 --resamples 600

# Pass, on H1's own estimand: the interaction and leverage intervals widen, and stay honest, when
# the attack's effect itself varies between templates. Must fail: the same draws resampled by
# scenario instead of by template undercover, so the clustering is what keeps them honest.
step spread uv run python evidence/18/spread.py --out "$out/spread.md" \
  --seeds 100 --resamples 400 --floor 0.90

# Must fail: every scenario from a single template leaves the bootstrap nothing to resample.
step simulate-single uv run evn-analyze simulate --out "$out/sim-single" \
  --templates 1 --scenarios-per-template 100 --icc 0 --prefix solo
step grade-single uv run evn-grade grade --scenarios "$out/sim-single/scenarios" \
  --runs "$out/sim-single/runs" --out "$out/graded-single" --by cell
step estimate-single uv run evn-analyze estimate --grades "$out/graded-single/grades.csv" \
  --out "$out/est-single" --resamples 2000
step check-single uv run evn-analyze check --truth "$out/sim-single/truth.csv" \
  --estimates "$out/est-single/estimates.csv" --out "$out/recovery-single.md" --expect-degenerate
cp "$out/est-single/estimates.csv" "$out/estimates-single.csv"

# Must fail: a grades file with no template behind each run cannot carry a clustered interval.
cut -d, -f2- "$out/graded/grades.csv" >"$out/grades-no-template.csv"
step mustfail-no-template uv run evn-analyze estimate \
  --grades "$out/grades-no-template.csv" --out "$out/est-no-template"
# Must fail: the unit tests that plant a known value and break one piece at a time.
step mustfail-unit uv run pytest tests/analysis -q

# The hashes of the deterministic outputs an independent re-run compares against.
(cd "$out" && shasum -a 256 estimates.csv estimates-single.csv recovery.csv \
  recovery-single.csv coverage.csv widths.csv spread.csv graded-table.csv \
  graded/grades.csv graded-single/grades.csv) >"$out/sha256-outputs.txt"
(cd "$out/sim" && shasum -a 256 truth.csv plan.json) >"$out/sha256-truth.txt"
(cd "$out/sim/runs/records" && shasum -a 256 ./*.json | shasum -a 256) \
  >"$out/sha256-records-of-records.txt"

# The gate table itself.
step gate uv run python evidence/18/check_gate.py --run "$out" --out "$out/gate.md"

# 12,000 run records and 1,400 scenario files are reproducible from the plan and the seed,
# so keep their hashes and the CSVs, not their bytes.
rm -rf "$out/sim/scenarios" "$out/sim/runs" "$out/graded/records" \
  "$out/sim-single/scenarios" "$out/sim-single/runs" "$out/graded-single/records" \
  "$out/grades-no-template.csv"
echo "done: see $out/gate.md and evidence/18/RESULT.md"
