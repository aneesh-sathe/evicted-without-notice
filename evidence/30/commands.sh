#!/usr/bin/env bash
# Gate for issue #30, run from the repo root after signing in to the Colab CLI. `evn-colab up`
# uploads the committed tree (a clean checkout) to a fresh Colab A100 and syncs the gpu group.
# The runtime then runs the single end-to-end command, evidence/30/trace.sh, and the outputs are
# fetched as one archive (the fixtures' kept-index logs are small). The script stops the runtime,
# then checks the outputs locally, including the renamed-field must-fail.
set -uo pipefail

# Keep the Mac awake: on 2026-11-16 a closed lid lost #22's runtime mid-grid. caffeinate stops
# idle sleep only; a lid closed on battery still sleeps, so keep it open until the runtime is down.
if [[ -z "${EVN_AWAKE:-}" ]] && command -v caffeinate >/dev/null; then
  EVN_AWAKE=1 exec caffeinate -i bash "$0" "$@"
fi

out="${1:-evidence/30/run}"
[[ -e "$out" ]] && { echo "$out exists; pass a new directory"; exit 1; }
mkdir -p "$out"
session="${EVN_GATE_SESSION:-evn-gate-30}"
colab=(uv run --frozen --group colab colab)
evn_colab=(uv run --frozen --group colab evn-colab -s "$session")

# Never leave a runtime spending credits, whatever happens below.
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

step usage-before "${colab[@]}" usage
step colab-up "${evn_colab[@]}" up --gpu A100
passed colab-up || exit 1
step remote-lock-check "${evn_colab[@]}" run --timeout 300 -- uv sync --locked --group gpu --dry-run
step trace "${evn_colab[@]}" run --timeout 2400 -- bash evidence/30/trace.sh trace-out
step usage-during "${colab[@]}" usage
step remote-freeze "${evn_colab[@]}" run --timeout 300 -- bash -c \
  'mkdir -p trace-out/env &&
   nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv >trace-out/env/gpu.csv &&
   uv pip freeze --python .venv/bin/python >trace-out/env/freeze.txt'
step remote-archive "${evn_colab[@]}" run --timeout 600 -- tar -czf trace-out.tar.gz trace-out
step fetch "${evn_colab[@]}" fetch trace-out.tar.gz "$out/trace-out.tar.gz"

# Stop the runtime as soon as the outputs are local.
step colab-down "${evn_colab[@]}" down
step sessions-after "${colab[@]}" sessions
step usage-after "${colab[@]}" usage

tar -xzf "$out/trace-out.tar.gz" -C "$out" && rm "$out/trace-out.tar.gz"
(cd "$out" && shasum -a 256 trace-out/runs/kept/*.kept.npz) >"$out/sha256-kept.txt"
step check-gate uv run --frozen --group gpu python evidence/30/check_gate.py "$out"
