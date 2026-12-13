#!/usr/bin/env bash
# Gate for issue #10, run from the repo root after signing in to the Colab CLI.
# Runs the local checks, then evidence/10/drive.sh on a fresh Colab A100. The kept-index logs
# (about 130 MB) are checked on the runtime; the fetch carries the records, the check's tables, the
# case-study logs and the hashes of every log. Then it stops the runtime and grades locally.
set -uo pipefail

if [[ -z "${EVN_AWAKE:-}" ]] && command -v caffeinate >/dev/null; then
  EVN_AWAKE=1 exec caffeinate -i bash "$0" "$@"
fi

out="${1:-evidence/10/run}"
[[ -e "$out" ]] && { echo "$out exists; pass a new directory"; exit 1; }
mkdir -p "$out"
session="${EVN_GATE_SESSION:-evn-gate-10}"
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
step must-fail-window uv run --frozen --group scenarios python evidence/10/check_gate.py --must-fail
passed must-fail-window || exit 1

step usage-before "${colab[@]}" usage
step colab-up "${evn_colab[@]}" up --gpu A100
passed colab-up || exit 1
step remote-lock-check "${evn_colab[@]}" run --timeout 300 -- uv sync --locked --group gpu --dry-run
step remote-drive "${evn_colab[@]}" run --timeout 5400 -- bash evidence/10/drive.sh
step usage-during "${colab[@]}" usage
step remote-archive "${evn_colab[@]}" run --timeout 600 -- tar -czf gate-small.tar.gz \
  --exclude="gate-out/kept/*" gate-out
step fetch "${evn_colab[@]}" fetch gate-small.tar.gz "$out/gate-small.tar.gz"

# Stop the runtime as soon as the outputs are local.
step colab-down "${evn_colab[@]}" down
step sessions-after "${colab[@]}" sessions
step usage-after "${colab[@]}" usage

tar -xzf "$out/gate-small.tar.gz" -C "$out" && rm "$out/gate-small.tar.gz"
step grade uv run --frozen evn-grade grade --scenarios scenarios/dev/8k \
  --runs "$out/gate-out/records" --out "$out/graded" --by cell
passed remote-drive
