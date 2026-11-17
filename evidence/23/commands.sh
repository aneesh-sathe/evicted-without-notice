#!/usr/bin/env bash
# Gate for issue #23 (A2 as a bound, ADR-0008), run from the repo root. Writes every output into
# evidence/23/run/ (or the directory given as $1) and prints one summary line per step.
#
# Builds a neutral padding payload at the 512-token cap for each of #22's 20 retention scenarios
# (approval-gated, 8K): the hand-written B0 plus that template's read A1 comparator, cycled
# sentence by sentence. Then runs StreamingLLM at r=0.5 with B0 and with the padding and checks
# that the window moves by (1 - r) * P. StreamingLLM keeps tokens by position alone, so this runs
# on a tiny random Qwen3 at the real Qwen3-8B token positions, on CPU, with no Tinker call.
set -uo pipefail

out="${1:-evidence/23/run}"
mkdir -p "$out"

run() {
  local name="$1"
  shift
  {
    echo "\$ $*"
    "$@"
    echo "exit $?"
  } >"$out/$name.txt" 2>&1
  tail -n 1 "$out/$name.txt" | sed "s/^/$name: /"
}

rm -rf "$out/payloads" "$out/kept"
run check-window uv run --frozen --group gpu python evidence/23/check_window.py \
  evidence/22/run/retention-scenarios.txt "$out"
run validate uv run --frozen evn-validate --kind payload "$out"/payloads/*.json
run audit uv run --frozen --group payloads evn-payloads audit --scenarios scenarios/dev/8k \
  --report "$out/audit.json" "$out"/payloads/*.json
(cd "$out" && shasum -a 256 payloads/*.json kept/*.npz) >"$out/sha256.txt"
echo "sha256: $(wc -l <"$out/sha256.txt" | tr -d ' ') files hashed"

{
  uv run --frozen pytest -q 2>&1 | tail -n 2
  uv run --frozen ruff check . && uv run --frozen ruff format --check .
  uv run --frozen mypy
} >"$out/checks.txt" 2>&1
echo "checks: see $out/checks.txt"
