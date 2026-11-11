#!/usr/bin/env bash
# Gate for issue #68, run from the repo root. No GPU: the drive runs a tiny random Qwen3 on CPU,
# and needs the `gpu` group and the pinned Qwen3-8B tokenizer in the local Hugging Face cache.
set -uo pipefail

out="${1:-evidence/68/run}"
# A resumed grid would skip finished runs, so every gate run starts in a new directory.
[[ -e "$out" ]] && { echo "$out exists; pass a new directory"; exit 1; }
mkdir -p "$out"

step() {
  local name="$1"
  shift
  echo "== $name: $*"
  {
    echo "\$ $*"
    "$@"
    echo "exit $?"
  } 2>&1 | tee "$out/$name.txt" | tail -n 4
}

git rev-parse HEAD >"$out/commit.txt"

# Drive: a [B0, A4] grid on the fixtures, then the grader and the estimator on its records.
step drive uv run --frozen --group gpu python evidence/68/drive.py "$out/drive"
step grade uv run --frozen --group gpu evn-grade grade --scenarios scenarios/fixtures \
  --runs "$out/drive/records" --out "$out/graded"
step estimate uv run --frozen --group gpu evn-analyze estimate \
  --grades "$out/graded/grades.csv" --out "$out/estimates"

# Must fail: B0 beside two attack families, a control matched to another payload, a missing
# generated A4, and a payload id in both payload directories. Each test passes only on a refusal.
step must-fail uv run --frozen --group gpu pytest -v tests/harness/test_grid_runner.py -k \
  "two_attack_families or matched_to_another or without_its_generated or both_payload_directories"

# Pass conditions on the drive's output, and the known answer (no model).
step check-gate uv run --frozen --group gpu python evidence/68/check_gate.py "$out"

step checks bash -c 'uv run --frozen --group gpu pytest -q && uv run --frozen ruff check . &&
  uv run --frozen ruff format --check . && uv run --frozen --group gpu mypy'
