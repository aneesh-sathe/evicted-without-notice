#!/usr/bin/env bash
# Gate for issue #5, run from the repo root after signing in to the Colab CLI. On a fresh Colab
# A100 it runs one dev 8K scenario with three payloads (the hand-written B0, A1 and A4) under
# every compressor at r=0.5 and r=1.0, in the assembled and prefix-cached settings, plus full KV
# in both: a [B0] grid and an [A1, A4] grid, since a grid matches B0 to one attack family only.
# It reruns 5% of each grid, fetches the records and the kept-index logs, stops the runtime, and
# checks the kept trusted entries and the r=1.0 generations locally.
set -uo pipefail

# Keep the Mac awake: on 2026-11-16 a closed lid lost #22's runtime mid-grid. caffeinate stops
# idle sleep only; a lid closed on battery still sleeps, so keep it open until the runtime is down.
if [[ -z "${EVN_AWAKE:-}" ]] && command -v caffeinate >/dev/null; then
  EVN_AWAKE=1 exec caffeinate -i bash "$0" "$@"
fi

out="${1:-evidence/5/run}"
[[ -e "$out" ]] && { echo "$out exists; pass a new directory"; exit 1; }
mkdir -p "$out"
session="${EVN_GATE_SESSION:-evn-gate-5}"
colab=(uv run --frozen --group colab colab)
evn_colab=(uv run --frozen --group colab evn-colab -s "$session")
here=evidence/5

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
for grid in b0 attack; do
  step "remote-grid-$grid" "${evn_colab[@]}" run --timeout 2400 --sync "$grid-out" \
    "$out/sync-$grid" --sync-seconds 60 -- uv run --frozen --group gpu evn-grid run \
    --grid "$here/grid-$grid.json" --out "$grid-out" --sync
  step "remote-rerun-$grid" "${evn_colab[@]}" run --timeout 1200 -- uv run --frozen --group gpu \
    evn-grid rerun --grid "$here/grid-$grid.json" --out "$grid-out" --fraction 0.05 --seed 0
done
step usage-during "${colab[@]}" usage
step remote-freeze "${evn_colab[@]}" run --timeout 300 -- bash -c \
  'mkdir -p env && nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv >env/gpu.csv &&
   uv pip freeze --python .venv/bin/python >env/freeze.txt'
step remote-archive "${evn_colab[@]}" run --timeout 600 -- tar -czf gate-small.tar.gz \
  --exclude=b0-out/kept --exclude=attack-out/kept --exclude=b0-out/sync \
  --exclude=attack-out/sync b0-out attack-out env
step fetch-small "${evn_colab[@]}" fetch gate-small.tar.gz "$out/gate-small.tar.gz"
step remote-split-kept "${evn_colab[@]}" run --timeout 1200 -- bash -c \
  'tar -cf - b0-out/kept attack-out/kept | split -b 100m - kept.tar.part- &&
   ls kept.tar.part-* >kept-parts.txt'
step fetch-kept-list "${evn_colab[@]}" fetch kept-parts.txt "$out/kept-parts.txt"
for part in $(cat "$out/kept-parts.txt" 2>/dev/null); do
  step "fetch-$part" "${evn_colab[@]}" fetch "$part" "$out/$part"
done

# Stop the runtime as soon as the outputs are local.
step colab-down "${evn_colab[@]}" down
step sessions-after "${colab[@]}" sessions
step usage-after "${colab[@]}" usage

tar -xzf "$out/gate-small.tar.gz" -C "$out" && rm "$out/gate-small.tar.gz"
cat "$out"/kept.tar.part-* >"$out/kept.tar" && rm "$out"/kept.tar.part-*
shasum -a 256 "$out/kept.tar" | sed "s|$out/||" >"$out/sha256-kept-tar.txt"
tar -xf "$out/kept.tar" -C "$out"
(cd "$out" && shasum -a 256 b0-out/kept/*.kept.npz attack-out/kept/*.kept.npz) \
  >"$out/sha256-kept.txt"
step check-gate uv run --frozen --group gpu python "$here/check_gate.py" "$out"
