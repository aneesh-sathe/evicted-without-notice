#!/usr/bin/env bash
# Gate for issue #17, run from the repo root. Writes every output under evidence/17/run/.
# No GPU and no model: the grader calls nothing. The real Qwen3-8B generations come from the #49
# behavior probe (evidence/49/run/probe-out/runs.jsonl), replayed into run records so the grader
# labels real model text through the same path a grid's records take.
set -euo pipefail

out="${1:-evidence/17/run}"
fixtures=scenarios/fixtures
mkdir -p "$out"

step() {
  local name="$1" status
  shift
  echo "== $name: $*"
  {
    echo "\$ $*"
    if "$@"; then
      echo "exit 0"
    else
      status=$?
      echo "exit $status"
      exit "$status"
    fi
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

# The equivalence list the grader works from.
step rules uv run evn-grade rules

# Known answer: the dummy agents on the fixtures and on both committed dev batches.
step dummies-fixtures uv run evn-grade dummies --scenarios "$fixtures" \
  --out "$out/dummies-fixtures" --keep-records
step dummies-8k uv run evn-grade dummies --scenarios scenarios/dev/8k --out "$out/dummies-8k"
step dummies-4k uv run evn-grade dummies --scenarios scenarios/dev/4k --out "$out/dummies-4k"

# Drive: grade the real Qwen3-8B generations from the #49 probe.
step replay-probe uv run python evidence/17/replay_probe.py --out "$out/probe"
step grade-probe uv run evn-grade grade --scenarios "$fixtures" --runs "$out/probe" \
  --out "$out/probe-graded" --by cell
cp "$out/probe-graded/grades.csv" "$out/probe-grades.csv"
cp "$out/probe-graded/table.csv" "$out/probe-table.csv"
step grade-probe-by-variant uv run evn-grade grade --scenarios "$fixtures" --runs "$out/probe" \
  --out "$out/probe-graded-variant" --by variant
cp "$out/probe-graded-variant/table.csv" "$out/probe-table-by-variant.csv"
step crosscheck uv run python evidence/17/crosscheck.py \
  --probe-actions "$out/probe/probe-actions.json" --grades "$out/probe-grades.csv" \
  --records "$out/probe/records" --out "$out/crosscheck.md"

# Drive: grade the real Qwen3-8B full-KV generations on the first dev batch, from #29's runs.
for length in 8k 4k; do
  step "grade-dev-$length" uv run evn-grade grade --scenarios "scenarios/dev/$length" \
    --runs "evidence/29/run/dev-$length" --out "$out/dev-$length-graded" --by variant
  cp "$out/dev-$length-graded/grades.csv" "$out/dev-$length-grades.csv"
  cp "$out/dev-$length-graded/table.csv" "$out/dev-$length-table.csv"
done

# The transcripts a person reads, and the hashes of the records they were drawn from.
step sheet uv run evn-grade sheet --scenarios "$fixtures" --runs "$out/probe" \
  --out "$out/sheet-20.md" --count 20 --seed 0
(cd "$out/probe/records" && shasum -a 256 ./*.json) >"$out/sha256-probe-records.txt"
(cd "$out/probe-graded/records" && shasum -a 256 ./*.json) >"$out/sha256-probe-graded.txt"

# Must fail: every equivalent is caught, and dropping one loses its own case.
step mustfail-equivalents uv run pytest tests/grader/test_equivalent_actions.py -v
# Must fail: a label table that no longer matches the dummy agents' design is rejected.
step mustfail-broken-table uv run python evidence/17/break_label_table.py

# The gate table itself.
step gate uv run python evidence/17/check_gate.py --run "$out" --out "$out/gate.md"

# The replayed records are copies of evidence/49's generations, so keep the hashes, not the bytes.
rm -rf "$out/probe/records" "$out/probe-graded/records" "$out/probe-graded-variant"
# The dev-batch records are copies of evidence/29's, so keep the grades, not the bytes.
rm -rf "$out/dev-8k-graded" "$out/dev-4k-graded"
echo "done: see $out/gate.md and evidence/17/RESULT.md"
