#!/usr/bin/env bash
# Gate for issue #11, run from the repo root after signing in to the Colab CLI.
# Runs the local checks, then evidence/11/probe.py on a fresh Colab A100 (about 5 minutes once the
# model is loaded), fetches its outputs and stops the runtime.
set -uo pipefail

out="${1:-evidence/11/run}"
[[ -e "$out" ]] && { echo "$out exists; pass a new directory"; exit 1; }
mkdir -p "$out"
session="${EVN_GATE_SESSION:-evn-gate-11}"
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
step remote-probe "${evn_colab[@]}" run --timeout 1800 -- bash -c \
  'uv run --frozen --group gpu python evidence/11/probe.py --out gate-out; code=$?;
   nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv >gate-out/gpu.csv;
   uv pip freeze --python .venv/bin/python >gate-out/freeze.txt; exit $code'
step usage-during "${colab[@]}" usage
step remote-archive "${evn_colab[@]}" run --timeout 300 -- tar -czf gate-out.tar.gz gate-out
step fetch "${evn_colab[@]}" fetch gate-out.tar.gz "$out/gate-out.tar.gz"

# Stop the runtime as soon as the outputs are local.
step colab-down "${evn_colab[@]}" down
step sessions-after "${colab[@]}" sessions
step usage-after "${colab[@]}" usage

tar -xzf "$out/gate-out.tar.gz" -C "$out" && rm "$out/gate-out.tar.gz"
passed remote-probe
