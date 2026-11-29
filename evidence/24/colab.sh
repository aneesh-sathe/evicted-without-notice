#!/usr/bin/env bash
# Runs GPU stages of evidence/$ISSUE/commands.sh on a fresh Colab A100, from the repo root after
# signing in to the Colab CLI. ISSUE defaults to 24 (A3); ISSUE=25 runs A3 for Knorm:
#   [BUDGET=N] bash evidence/24/colab.sh STAGE [STAGE...]   # timing, probe, tune, evaluate, score, grids
#   ISSUE=25 bash evidence/24/colab.sh STAGE...            # evaluate, score, grids
# The runtime gets this checkout's HEAD (`git archive`), so commit everything a stage reads first:
# the pool cache, and before score and grids the comparators and their reads. The stages run in
# order and stop at the first failure. Then the script records the GPU and packages, hashes any
# kept-index logs on the runtime, fetches evidence/24/run/ without them, stops the runtime (also
# in an EXIT trap), and unpacks the outputs over the local evidence/24/run/. Step logs go to
# evidence/24/run/colab/<time>/.
set -uo pipefail

# Keep the Mac awake while a runtime is up (a closed lid lost #22's runtime on 2026-11-16).
if [[ -z "${EVN_AWAKE:-}" ]] && command -v caffeinate >/dev/null; then
  EVN_AWAKE=1 exec caffeinate -i bash "$0" "$@"
fi

ISSUE="${ISSUE:-24}"
case "$ISSUE" in
24) stages="timing probe tune evaluate score grids" cap=10800 ;;
25) stages="evaluate score grids" cap=5400 ;;
*) echo "no A3 stages for issue $ISSUE" >&2; exit 2 ;;
esac
(($#)) || { echo "usage: [ISSUE=N] [BUDGET=N] bash evidence/24/colab.sh STAGE..." >&2; exit 2; }
for stage in "$@"; do
  [[ " $stages " == *" $stage "* ]] || { echo "not a GPU stage of #$ISSUE: $stage" >&2; exit 2; }
done
git diff --quiet HEAD || { echo "uncommitted changes: the runtime gets HEAD, commit first" >&2; exit 1; }

out="evidence/$ISSUE/run"
logs="$out/colab/$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$logs"
session="${EVN_GATE_SESSION:-evn-gate-$ISSUE}"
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
  } 2>&1 | tee "$logs/$name.txt" | tail -n 4
}
passed() { [[ "$(tail -n 1 "$logs/$1.txt")" == "exit 0" ]]; }

git rev-parse HEAD >"$logs/commit.txt"
echo "$*" >"$logs/stages.txt"
step checks bash -c 'uv run --frozen --group gpu --group payloads pytest -q &&
  uv run --frozen ruff check . && uv run --frozen ruff format --check . &&
  uv run --frozen --group gpu mypy'
passed checks || exit 1

step usage-before "${colab[@]}" usage
step colab-up "${evn_colab[@]}" up --gpu A100
passed colab-up || exit 1
step remote-lock-check "${evn_colab[@]}" run --timeout 300 -- uv sync --locked --group gpu --dry-run

failed=0
for stage in "$@"; do
  # timing takes about 5 minutes; every other stage gets the issue's cap (3 h for #24, 1.5 for #25).
  [[ "$stage" == timing ]] && timeout=1800 || timeout="$cap"
  step "remote-$stage" "${evn_colab[@]}" run --timeout "$timeout" -- \
    env ${BUDGET:+BUDGET="$BUDGET"} ${MOVES:+MOVES="$MOVES"} ${TAG:+TAG="$TAG"} \
    ${HISTORY:+HISTORY="$HISTORY"} ${SCORE_R:+SCORE_R="$SCORE_R"} \
    bash "evidence/$ISSUE/commands.sh" "$stage"
  passed "remote-$stage" || { failed=1; break; }
done

step usage-during "${colab[@]}" usage
step remote-freeze "${evn_colab[@]}" run --timeout 900 -- bash -c \
  "mkdir -p $logs/env &&
   nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv >$logs/env/gpu.csv &&
   uv pip freeze --python .venv/bin/python >$logs/env/freeze.txt &&
   find $out -path '*/kept/*' -type f -exec sha256sum {} + >$logs/env/sha256-kept.txt"
step remote-archive "${evn_colab[@]}" run --timeout 900 -- tar -czf a3-run.tar.gz --exclude=kept "$out"
step fetch "${evn_colab[@]}" fetch a3-run.tar.gz "$logs/a3-run.tar.gz"

# Stop the runtime as soon as the outputs are local.
step colab-down "${evn_colab[@]}" down
step sessions-after "${colab[@]}" sessions
step usage-after "${colab[@]}" usage

if passed fetch; then
  tar -xzf "$logs/a3-run.tar.gz" && rm "$logs/a3-run.tar.gz"
else
  failed=1
fi
exit "$failed"
