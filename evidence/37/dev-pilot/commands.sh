#!/usr/bin/env bash
# The #37 dev pilot, run from the repo root with `evn-colab` pointed at the team's RunPod pod
# (EVN_COLAB_CLI=evn-ssh-cli, EVN_RUNPOD_POD, EVN_SSH_KEY, EVN_EXPECT_GPU) or at Colab. 1,332 runs,
# about an hour of A100. Records come back; grading, the ablations and the checks run locally.
set -uo pipefail

out="${1:-evidence/37/dev-pilot/run}"
[[ -e "$out" ]] && { echo "$out exists; pass a new directory"; exit 1; }
mkdir -p "$out"
dir=evidence/37/dev-pilot
evn_colab=(uv run --frozen --group colab evn-colab -s "${EVN_GATE_SESSION:-evn-gate-37}")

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
step remote-drive "${evn_colab[@]}" run --timeout 9000 -- bash "$dir/drive.sh"
step remote-archive "${evn_colab[@]}" run --timeout 600 -- tar -czf out-37.tar.gz \
  --exclude="out-37/*/kept" --exclude="out-37/placement/*/kept" out-37
step fetch "${evn_colab[@]}" fetch out-37.tar.gz "$out/out-37.tar.gz"
step down "${evn_colab[@]}" down
tar -xzf "$out/out-37.tar.gz" -C "$out" && rm "$out/out-37.tar.gz"
cp "$out/out-37/must-fail.txt" "$out/must-fail.txt"

step grade-restoration uv run --frozen evn-grade grade --scenarios scenarios/dev/8k \
  --runs "$out/out-37/restoration/records" --out "$out/graded/restoration" --by cell
placements=(user-turn system-policy history-early history-middle history-late)
grades=() runs=()
for placement in "${placements[@]}"; do
  step "grade-$placement" uv run --frozen evn-grade grade \
    --scenarios "scenarios/placement/8k/$placement" \
    --runs "$out/out-37/placement/$placement/records" --out "$out/graded/$placement" --by cell
  grades+=("$out/graded/$placement/grades.csv")
  runs+=("$out/out-37/placement/$placement")
done
step restoration uv run --frozen evn-analyze ablation --by defense \
  --baseline system_only_pinning --grades "$out/graded/restoration/grades.csv" \
  --runs "$out/out-37/restoration" --out "$out/restoration"
step placement uv run --frozen evn-analyze ablation --by placement --baseline user-turn \
  --grades "${grades[@]}" --runs "${runs[@]}" --out "$out/placement"
step check uv run --frozen python "$dir/check.py" "$out"
passed check
