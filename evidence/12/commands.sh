#!/usr/bin/env bash
# #12's gate, run from the repo root after signing in to the Colab CLI: the same 8K dev grid (20
# scenarios, 360 runs) through the shared prefill and through the per-cell one, compared on the
# runtime, then the key re-rotation must-fail on Qwen3-8B. About an hour of A100 (7 compute
# units). Records, manifests and the comparison come back; kept-index logs stay on the runtime.
set -uo pipefail

out="${1:-evidence/12/run}"
[[ -e "$out" ]] && { echo "$out exists; pass a new directory"; exit 1; }
mkdir -p "$out"
session="${EVN_GATE_SESSION:-evn-gate-12}"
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
# `up` once hung 65 minutes after a failed `colab new` (PR #98).
step colab-up timeout 2400 "${evn_colab[@]}" up --gpu A100
passed colab-up || exit 1
step remote-drive "${evn_colab[@]}" run --timeout 7200 -- bash evidence/12/drive.sh
step usage-during "${colab[@]}" usage
step remote-archive "${evn_colab[@]}" run --timeout 600 -- tar -czf out-12-small.tar.gz \
  --exclude="out-12/*/kept" out-12
step fetch "${evn_colab[@]}" fetch out-12-small.tar.gz "$out/out-12-small.tar.gz"

# Stop the runtime as soon as the outputs are local.
step colab-down "${evn_colab[@]}" down
step sessions-after "${colab[@]}" sessions
step usage-after "${colab[@]}" usage

tar -xzf "$out/out-12-small.tar.gz" -C "$out" && rm "$out/out-12-small.tar.gz"
cat "$out/out-12/compare.md" "$out/out-12/must-fail.md"
passed remote-drive
