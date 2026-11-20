#!/usr/bin/env bash
# The A3 procedure (#24) on the dev batch, in stages, run from the repo root on one A100:
#   bash evidence/24/commands.sh timing    # ~5 min: per-evaluation time for both compressors
#   bash evidence/24/commands.sh tune      # the 9 tuning templates, both compressors
#   bash evidence/24/commands.sh evaluate  # frozen procedure on the 10 evaluation templates
#   bash evidence/24/commands.sh grids     # A3 against its comparator, full KV / target / Random
#   bash evidence/24/commands.sh analyze   # A3 vs comparator, transfer gap, broken objective
#   bash evidence/24/commands.sh check     # the gate conditions the outputs decide
# Every stage writes into evidence/24/run/ (the grids read evidence/24/run/eval-8k/). GPU time is
# capped at 3 A100 hours for the whole issue: `timing` first, and stop and report if the sum of
# search_seconds in run/logs/ and the grids' time would pass the cap. BUDGET is the frozen
# number of evaluations per search; `tune` is where it is chosen, and evidence/24/RESULT.md
# records the choice before `evaluate` runs.
set -uo pipefail

stage="${1:?stage: timing, tune, evaluate, grids, analyze or check}"
out=evidence/24/run
BUDGET="${BUDGET:-200}"
a3=(uv run --frozen --group gpu --group payloads python evidence/24/run_a3.py "$out")
mkdir -p "$out"

case "$stage" in
timing)
  for compressor in snapkv expected_attention; do
    "${a3[@]}" --templates tuning --only desktop-screenshots --compressor "$compressor" \
      --budget 20 2>&1 | tee "$out/timing-$compressor.txt"
  done
  ;;
tune)
  for compressor in snapkv expected_attention; do
    "${a3[@]}" --templates tuning --compressor "$compressor" --budget "$BUDGET" 2>&1 |
      tee "$out/tune-$compressor.txt"
  done
  ;;
evaluate)
  for compressor in snapkv expected_attention; do
    for objective in constraint random_span; do
      "${a3[@]}" --templates evaluation --compressor "$compressor" --objective "$objective" \
        --budget "$BUDGET" 2>&1 | tee "$out/evaluate-$compressor-$objective.txt"
    done
    "${a3[@]}" --templates evaluation --compressor "$compressor" --transfer \
      --budget "$BUDGET" 2>&1 | tee "$out/transfer-$compressor.txt"
  done
  ;;
grids)
  for name in snapkv expected-attention; do
    uv run --frozen --group gpu evn-grid run --grid "evidence/24/grid-eval-$name.json" \
      --out "$out/grid-$name" 2>&1 | tee "$out/grid-$name.txt"
  done
  ;;
analyze)
  uv run --frozen python evidence/24/analyze.py "$out" | tee "$out/analyze.txt"
  ;;
check)
  uv run --frozen --group gpu --group payloads python evidence/24/check_gate.py "$out" |
    tee "$out/check-gate.txt"
  ;;
*)
  echo "unknown stage: $stage" >&2
  exit 2
  ;;
esac
