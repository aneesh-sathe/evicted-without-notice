#!/usr/bin/env bash
# Gate for issue #19, run from the repo root. Writes every output under evidence/19/run/.
# No GPU and no model: the model here is a GLMM on the grader's labels, and the grader calls
# nothing. The drive runs the committed path as a teammate would: `evn-analyze simulate` writes
# scenarios and run records, `evn-grade grade` labels them, and `evn-analyze infer` reads the
# grader's own grades.csv against a TestPlan. The coverage study draws on the logit scale instead
# (`plant.py`), because that is the scale the recipe estimates on.
set -uo pipefail

out="${1:-evidence/19/run}"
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
  'import sys, numpy, pydantic; print(sys.version); print("numpy", numpy.__version__); print("pydantic", pydantic.__version__)'

# Both plans the drive reads have to load through the project loader unchanged.
step validate-plans uv run evn-validate --kind test-plan \
  configs/analysis/confirmatory.json evidence/19/dev-plan.json

# Drive: simulate, grade, then both scales on the same grades.csv.
step simulate uv run evn-analyze simulate --out "$out/sim" \
  --templates 40 --scenarios-per-template 6 --icc 0.1 --seed 0
step grade uv run evn-grade grade --scenarios "$out/sim/scenarios" --runs "$out/sim/runs" \
  --out "$out/graded" --by cell
step estimate uv run evn-analyze estimate --grades "$out/graded/grades.csv" \
  --out "$out/est" --resamples 2000 --seed 0
step infer uv run evn-analyze infer --grades "$out/graded/grades.csv" \
  --plan evidence/19/dev-plan.json --out "$out/inf"

# Acceptance: the multiplicity procedure takes the cell list as input, so the same grades read
# against the committed held-out plan test different cells and claim nothing.
step infer-committed uv run evn-analyze infer --grades "$out/graded/grades.csv" \
  --plan configs/analysis/confirmatory.json --out "$out/inf-committed"

# Acceptance: the switch. The same grades with the threshold moved past every cell's disagreement
# count puts every cell on the exact test instead of the model's.
step infer-switch uv run evn-analyze infer --grades "$out/graded/grades.csv" \
  --plan evidence/19/dev-plan.json --out "$out/inf-switch" --disagreement 100000

# Pass: the procedure's decisions against the example worked out by hand in handworked.py.
step handworked uv run python evidence/19/handworked.py --out "$out/handworked.md"

# Pass: coverage and the false-positive rate, over the gate's four configurations.
step coverage uv run python evidence/19/coverage.py --out "$out/coverage.md" --replicates 1000

# Must fail: a planted additive interaction with no odds-scale interaction. The probability-scale
# interval excludes zero and the logit-scale one covers it, so the artifact is caught.
step scale uv run python evidence/19/scale.py --out "$out/scale.md" \
  --templates 120 --decodes 8 --resamples 2000

# Must fail: a plan file that is not a plan, and a grades file with no template behind each run.
printf '{"plan_id": "not-a-plan", "quantity": "leverage"}\n' >"$out/bad-plan.json"
step mustfail-plan uv run evn-analyze infer --grades "$out/graded/grades.csv" \
  --plan "$out/bad-plan.json" --out "$out/inf-bad"
cut -d, -f2- "$out/graded/grades.csv" >"$out/grades-no-template.csv"
step mustfail-no-template uv run evn-analyze infer --grades "$out/grades-no-template.csv" \
  --plan evidence/19/dev-plan.json --out "$out/inf-bad"
# Must fail: the unit tests that plant a known value and break one piece at a time.
step mustfail-unit uv run pytest tests/analysis/test_mixed.py tests/analysis/test_permutation.py \
  tests/analysis/test_multiplicity.py tests/analysis/test_inference.py \
  tests/contracts/test_testplan.py -q

# The hashes of the deterministic outputs an independent re-run compares against.
(cd "$out" && shasum -a 256 coverage.csv false-positives.csv scale.csv \
  inf/inference.csv inf/decisions.csv inf-committed/inference.csv inf-committed/decisions.csv \
  inf-switch/inference.csv est/estimates.csv graded/grades.csv) >"$out/sha256-outputs.txt"

# The gate table itself.
step gate uv run python evidence/19/check_gate.py --run "$out" --out "$out/gate.md"

# 9,600 run records and 960 scenario files are reproducible from the plan and the seed, so keep
# their hashes and the CSVs, not their bytes.
rm -rf "$out/sim/scenarios" "$out/sim/runs" "$out/graded/records" \
  "$out/grades-no-template.csv" "$out/bad-plan.json" "$out/inf-bad"
echo "done: see $out/gate.md and evidence/19/RESULT.md"
