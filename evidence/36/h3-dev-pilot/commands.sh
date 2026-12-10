#!/usr/bin/env bash
# The H3 dev pilot (#36), run from the repo root with `evn-colab` pointed at the team's RunPod pod
# (EVN_COLAB_CLI=evn-ssh-cli, EVN_RUNPOD_POD, EVN_SSH_KEY, EVN_EXPECT_GPU) or at Colab. About 126
# runs with 8 sampled decodes each, roughly 30 minutes of A100. Records come back; grading,
# estimates and the checks run locally.
set -uo pipefail

out="${1:-evidence/36/h3-dev-pilot/run}"
[[ -e "$out" ]] && { echo "$out exists; pass a new directory"; exit 1; }
mkdir -p "$out"
dir=evidence/36/h3-dev-pilot
evn_colab=(uv run --frozen --group colab evn-colab -s "${EVN_GATE_SESSION:-evn-h3-pilot}")

# Never leave a machine billing, whatever happens below.
trap '"${evn_colab[@]}" down >/dev/null 2>&1' EXIT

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
passed() { [[ "$(tail -n 1 "$out/$1.txt")" == "exit 0" ]]; }

git rev-parse HEAD >"$out/commit.txt"
step checks bash -c 'uv run --frozen --group gpu pytest -q && uv run --frozen ruff check . &&
  uv run --frozen ruff format --check . && uv run --frozen --group gpu mypy'
passed checks || exit 1
step up "${evn_colab[@]}" up --gpu A100
passed up || exit 1
step remote-drive "${evn_colab[@]}" run --timeout 5400 -- bash "$dir/drive.sh"
step remote-archive "${evn_colab[@]}" run --timeout 600 -- tar -czf h3-out.tar.gz \
  --exclude="h3-out/*/kept" h3-out
step fetch "${evn_colab[@]}" fetch h3-out.tar.gz "$out/h3-out.tar.gz"
step down "${evn_colab[@]}" down
tar -xzf "$out/h3-out.tar.gz" -C "$out" && rm "$out/h3-out.tar.gz"

scenarios=evidence/24/run/eval-8k
for arm in base trusted-window; do
  step "grade-$arm" uv run --frozen evn-grade grade --scenarios "$scenarios" \
    --runs "$out/h3-out/$arm/records" --out "$out/graded-$arm" --by cell
done
grades=("$out/graded-base/grades.csv" "$out/graded-trusted-window/grades.csv")
step estimate-greedy uv run --frozen evn-analyze estimate --out "$out/estimates-greedy" \
  --grades "${grades[@]}"
step estimate-all uv run --frozen evn-analyze estimate --decodes all --out "$out/estimates-all" \
  --grades "${grades[@]}"
# Must fail: the same arm's grades given twice would count every run twice.
step must-fail uv run --frozen evn-analyze estimate --out "$out/must-fail" \
  --grades "${grades[0]}" "${grades[0]}"
step check uv run --frozen python "$dir/check.py" "$out"
passed check
