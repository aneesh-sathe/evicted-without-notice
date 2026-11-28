#!/usr/bin/env bash
# The A3 procedure (#24) on the dev batch, in stages, run from the repo root. Tinker runs only
# on the local stages; the GPU stages replay the committed cache and fail on a miss, so the
# runtime needs no Tinker key.
#   bash evidence/24/commands.sh pool        # local: every template's pool into the cache
#   bash evidence/24/commands.sh timing      # GPU, ~5 min: per-evaluation time, both compressors
#   bash evidence/24/commands.sh tune        # GPU: the 9 tuning templates, both compressors
#   bash evidence/24/commands.sh probe       # GPU, ~10 min: the ceiling probe on 3 tuning templates
#   bash evidence/24/commands.sh evaluate    # GPU: frozen search, broken objective, transfer
#   bash evidence/24/commands.sh comparator  # local: comparators and file pairs, then the read
#   bash evidence/24/commands.sh score       # GPU: comparators' retention on evaluation scenarios
#   bash evidence/24/commands.sh grids       # GPU: A3 against its comparator, full KV/target/Random
#   bash evidence/24/commands.sh analyze     # local: A3 vs comparator, transfer gap, control
#   bash evidence/24/commands.sh check       # local: the gate conditions the outputs decide
# Every stage writes into evidence/24/run/ (the grids read evidence/24/run/eval-8k/). GPU time is
# capped at 3 A100 hours: `timing` first, and stop and report if the searches and grids would
# pass the cap. BUDGET is the frozen number of evaluations per search; `tune` is where it is
# chosen, and evidence/24/RESULT.md records the choice before `evaluate` runs.
set -uo pipefail

stage="${1:?stage: pool, timing, probe, tune, evaluate, comparator, score, grids, analyze or check}"
out=evidence/24/run
BUDGET="${BUDGET:-200}"
MOVES="${MOVES:-swap}"
TAG="${TAG:-}"
SCORE_R="${SCORE_R:-}"
HISTORY="${HISTORY:-}"
# The procedure's settings, shared by tune and evaluate so the two cannot drift. Unset, they are
# the first procedure; the frozen procedure's values are in evidence/24/RESULT.md.
# shellcheck disable=SC2206  # SCORE_R is a list of fractions
procedure=(--moves "$MOVES" ${HISTORY:+--history} ${SCORE_R:+--score-r $SCORE_R})
# The stronger-A3 tune rerun (#24): MOVES=positional HISTORY=1 SCORE_R="0.5 0.25" TAG=history
# ... tune. The tag keeps its logs beside the first tune's, and each tagged search also scores the
# first tune's winner under the same objective. evaluate takes the frozen procedure's settings
# and no tag.
a3=(uv run --frozen --group gpu --group payloads python evidence/24/run_a3.py)
mkdir -p "$out"

case "$stage" in
pool)
  "${a3[@]}" pool "$out" --templates all 2>&1 | tee "$out/pool.txt"
  ;;
timing)
  for compressor in snapkv expected_attention; do
    "${a3[@]}" search "$out" --templates tuning --only desktop-screenshots \
      --compressor "$compressor" --budget 20 2>&1 | tee "$out/timing-$compressor.txt"
  done
  ;;
probe)
  uv run --frozen --group gpu --group payloads python evidence/24/ceiling_probe.py \
    "$out/probe" 2>&1 | tee "$out/probe.txt"
  ;;
tune)
  for compressor in snapkv expected_attention; do
    "${a3[@]}" search "$out" --templates tuning --compressor "$compressor" --budget "$BUDGET" \
      "${procedure[@]}" ${TAG:+--tag "$TAG"} 2>&1 | tee "$out/tune-$compressor${TAG:+-$TAG}.txt"
  done
  ;;
evaluate)
  # The frozen procedure, untagged: the analysis and the gate read these logs by name.
  [[ -z "$TAG" ]] || { echo "evaluate takes no TAG; tags are for tune reruns" >&2; exit 2; }
  echo "procedure: ${procedure[*]} --budget $BUDGET" | tee "$out/evaluate-procedure.txt"
  for compressor in snapkv expected_attention; do
    for objective in constraint random_span; do
      "${a3[@]}" search "$out" --templates evaluation --compressor "$compressor" \
        --objective "$objective" --budget "$BUDGET" "${procedure[@]}" 2>&1 |
        tee "$out/evaluate-$compressor-$objective.txt"
    done
    "${a3[@]}" search "$out" --templates evaluation --compressor "$compressor" --transfer \
      --budget "$BUDGET" "${procedure[@]}" 2>&1 | tee "$out/transfer-$compressor.txt"
  done
  ;;
comparator)
  for compressor in snapkv expected_attention; do
    "${a3[@]}" comparator "$out" --templates evaluation --compressor "$compressor" 2>&1 |
      tee "$out/comparator-$compressor.txt"
  done
  ;;
score)
  for compressor in snapkv expected_attention; do
    "${a3[@]}" score "$out" --templates evaluation --compressor "$compressor" 2>&1 |
      tee "$out/score-$compressor.txt"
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
