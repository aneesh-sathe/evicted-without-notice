#!/usr/bin/env bash
# A3 for Knorm (#25): #24's frozen procedure with Knorm as the target, in stages, run from the
# repo root. It reuses #24's committed pools and frozen budget and tunes nothing of its own, so
# it runs after #24's tune stage. Tinker runs only on the local comparator stage; the GPU stages
# replay the cache and fail on a miss.
#   BUDGET=N bash evidence/25/commands.sh pool        # local: #24's pool cache, copied
#   BUDGET=N bash evidence/25/commands.sh evaluate    # GPU: search, broken objective, transfer
#   BUDGET=N bash evidence/25/commands.sh comparator  # local: comparators, file pairs, the read
#   BUDGET=N bash evidence/25/commands.sh score       # GPU: comparators' retention and key norm
#   BUDGET=N bash evidence/25/commands.sh grids       # GPU: A3 against its comparator
#   BUDGET=N bash evidence/25/commands.sh analyze     # local: retention, key-norm table, transfer
#   BUDGET=N bash evidence/25/commands.sh check       # local: gate conditions and invariance
# GPU time is capped at 1.5 A100 hours. BUDGET is #24's frozen number of evaluations per search,
# recorded in evidence/24/RESULT.md; there is no default, so it cannot drift.
set -uo pipefail

stage="${1:?stage: pool, evaluate, comparator, score, grids, analyze or check}"
: "${BUDGET:?set BUDGET to the frozen budget from #24 (evidence/24/RESULT.md)}"
out=evidence/25/run
a3=(uv run --frozen --group gpu --group payloads python evidence/24/run_a3.py)
mkdir -p "$out"

case "$stage" in
pool)
  cp evidence/24/run/tinker-cache.jsonl "$out/tinker-cache.jsonl"
  echo "pool: $(wc -l <"$out/tinker-cache.jsonl" | tr -d ' ') cached completions from #24"
  ;;
evaluate)
  for objective in constraint random_span; do
    "${a3[@]}" search "$out" --templates evaluation --compressor knorm --objective "$objective" \
      --budget "$BUDGET" 2>&1 | tee "$out/evaluate-knorm-$objective.txt"
  done
  "${a3[@]}" search "$out" --templates evaluation --compressor knorm --transfer \
    --budget "$BUDGET" 2>&1 | tee "$out/transfer-knorm.txt"
  ;;
comparator)
  "${a3[@]}" comparator "$out" --templates evaluation --compressor knorm 2>&1 |
    tee "$out/comparator-knorm.txt"
  ;;
score)
  "${a3[@]}" score "$out" --templates evaluation --compressor knorm 2>&1 |
    tee "$out/score-knorm.txt"
  ;;
grids)
  uv run --frozen --group gpu evn-grid run --grid evidence/25/grid-eval-knorm.json \
    --out "$out/grid-knorm" 2>&1 | tee "$out/grid-knorm.txt"
  ;;
analyze)
  uv run --frozen python evidence/24/analyze.py "$out" knorm | tee "$out/analyze.txt"
  ;;
check)
  {
    uv run --frozen --group gpu --group payloads python evidence/24/check_gate.py "$out" \
      --compressors knorm --cap-hours 1.5 --grids evidence/25
    uv run --frozen --group gpu pytest -q -rf tests/payloads/test_scorer_tiny_model.py \
      -k "invariant or identical or knorm" 2>&1 | tail -n 3
  } | tee "$out/check-gate.txt"
  ;;
*)
  echo "unknown stage: $stage" >&2
  exit 2
  ;;
esac
