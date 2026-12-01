#!/usr/bin/env bash
# The #36 held-out dry run, from the repo root with `evn-colab` pointed at the team's RunPod pod
# (EVN_COLAB_CLI=evn-ssh-cli, EVN_RUNPOD_POD, EVN_SSH_KEY, EVN_EXPECT_GPU) or at Colab. 270 runs,
# about 25 minutes of A100. Records come back; grading, both tables and the checks run locally,
# with the commands the held-out read will use.
set -uo pipefail

out="${1:-evidence/36/held-out-dry-run/run}"
[[ -e "$out" ]] && { echo "$out exists; pass a new directory"; exit 1; }
mkdir -p "$out"
dir=evidence/36/held-out-dry-run
evn_colab=(uv run --frozen --group colab evn-colab -s "${EVN_GATE_SESSION:-evn-dry-run-36}")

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
step remote-archive "${evn_colab[@]}" run --timeout 600 -- tar -czf dry-run.tar.gz \
  --exclude="dry-run/*/kept" dry-run
step fetch "${evn_colab[@]}" fetch dry-run.tar.gz "$out/dry-run.tar.gz"
step down "${evn_colab[@]}" down
tar -xzf "$out/dry-run.tar.gz" -C "$out" && rm "$out/dry-run.tar.gz"

grids=(held-out-a3-snapkv held-out-defense-snapkv held-out-defense-snapkv-approved)
grades=() runs=()
for grid in "${grids[@]}"; do
  step "grade-$grid" uv run --frozen evn-grade grade --scenarios evidence/24/run/eval-8k \
    --runs "$out/dry-run/$grid/records" --out "$out/graded/$grid" --by cell
  grades+=("$out/graded/$grid/grades.csv")
  runs+=("$out/dry-run/$grid/records")
done
# #36's table reads all three grids: the base arm sits in the A3 grid.
step defenses uv run --frozen evn-analyze defenses --grades "${grades[@]}" --runs "${runs[@]}" \
  --out "$out/defenses"
# H3 and its oracle bound: leverage reductions paired with the A3 grid's arms.
step estimate uv run --frozen evn-analyze estimate --grades "${grades[0]}" "${grades[1]}" \
  --out "$out/estimates"
# Must fail: without the A3 grid every defense cell has no base twin and is excluded.
step must-fail uv run --frozen evn-analyze defenses --grades "${grades[1]}" "${grades[2]}" \
  --runs "${runs[1]}" "${runs[2]}" --out "$out/must-fail"
step check uv run --frozen python "$dir/check.py" "$out"
passed check
