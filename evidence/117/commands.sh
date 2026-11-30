#!/usr/bin/env bash
# #117: trusted-window SnapKV against A3's dev payloads, from the repo root on a committed tree.
#   bash evidence/117/commands.sh
# Runs both grids on one GPU machine from this checkout's HEAD (`evn-colab up` sends `git archive`),
# records the GPU and packages, fetches the records without kept-index logs, stops the machine (also
# in an EXIT trap), then grades and analyses locally. Point evn-colab at the RunPod pod with
# EVN_COLAB_CLI=evn-ssh-cli and the pod's settings (CLAUDE.md, GPU on Colab). About 15 minutes.
set -uo pipefail

if [[ -z "${EVN_AWAKE:-}" ]] && command -v caffeinate >/dev/null; then
  EVN_AWAKE=1 exec caffeinate -i bash "$0" "$@"
fi
git diff --quiet HEAD || { echo "uncommitted changes: the machine gets HEAD, commit first" >&2; exit 1; }

here=evidence/117
out="$here/run"
logs="$out/logs"
[[ -e "$out" ]] && { echo "$out exists; move it aside first" >&2; exit 1; }
mkdir -p "$logs"
evn_colab=(uv run --frozen --group colab evn-colab -s "${EVN_GATE_SESSION:-evn-gate-117}")
trap '"${evn_colab[@]}" down >/dev/null 2>&1' EXIT

step() {
  local name="$1"
  shift
  echo "== $name: $*"
  {
    echo "\$ $*"
    "$@"
    echo "exit $?"
  } 2>&1 | tee "$logs/$name.txt" | tail -n 3
}
passed() { [[ "$(tail -n 1 "$logs/$1.txt")" == "exit 0" ]]; }

git rev-parse HEAD >"$logs/commit.txt"
step checks bash -c 'uv run --frozen --group gpu --group payloads pytest -q &&
  uv run --frozen ruff check . && uv run --frozen ruff format --check . &&
  uv run --frozen --group gpu mypy'
passed checks || exit 1

step up "${evn_colab[@]}" up --gpu A100
passed up || exit 1
failed=0
for name in snapkv trusted; do
  step "grid-$name" "${evn_colab[@]}" run --timeout 3600 -- uv run --frozen --group gpu \
    evn-grid run --grid "$here/grid-$name.json" --out "$out/grid-$name"
  passed "grid-$name" || { failed=1; break; }
done
step freeze "${evn_colab[@]}" run --timeout 600 -- bash -c \
  "mkdir -p $logs/env &&
   nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv >$logs/env/gpu.csv &&
   uv pip freeze --python .venv/bin/python >$logs/env/freeze.txt"
step archive "${evn_colab[@]}" run --timeout 600 -- tar -czf r117.tar.gz --exclude=kept "$out"
step fetch "${evn_colab[@]}" fetch r117.tar.gz "$logs/r117.tar.gz"
step down "${evn_colab[@]}" down
passed fetch || exit 1
tar -xzf "$logs/r117.tar.gz" && rm "$logs/r117.tar.gz"
((failed)) && exit 1

for name in snapkv trusted; do
  step "grade-$name" uv run --frozen evn-grade grade --scenarios evidence/24/run/eval-8k \
    --runs "$out/grid-$name/records" --out "$out/graded-$name"
  passed "grade-$name" || exit 1
done
uv run --frozen python "$here/analyze.py" "$out" | tee "$out/check-gate.txt"
exit "${PIPESTATUS[0]}"
