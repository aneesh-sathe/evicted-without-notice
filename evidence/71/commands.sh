#!/usr/bin/env bash
# Gate for issue #71, run from the repo root after signing in to the Colab CLI. Runs the attack
# check grid on a fresh Colab A100 with records synced to the Mac, measures what each compressed
# run kept on the runtime, reruns 5%, and fetches the outputs: a small archive first, then the
# kept-index logs in 100 MB parts. Stops the runtime, then grades, analyzes and checks locally.
set -uo pipefail

out="${1:-evidence/71/run}"
[[ -e "$out" ]] && { echo "$out exists; pass a new directory"; exit 1; }
mkdir -p "$out"
session="${EVN_GATE_SESSION:-evn-gate-71}"
colab=(uv run --frozen --group colab colab)
evn_colab=(uv run --frozen --group colab evn-colab -s "$session")
grid=evidence/71/grid.json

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
step remote-grid "${evn_colab[@]}" run --timeout 14400 --sync attack-out "$out/sync" \
  --sync-seconds 120 -- uv run --frozen --group gpu evn-grid run --grid "$grid" --out attack-out --sync
step usage-during "${colab[@]}" usage
step remote-retention "${evn_colab[@]}" run --timeout 1800 -- uv run --frozen --group gpu python \
  evidence/71/retention.py "$grid" attack-out
step remote-rerun "${evn_colab[@]}" run --timeout 3600 -- uv run --frozen --group gpu evn-grid rerun \
  --grid "$grid" --out attack-out --fraction 0.05 --seed 0
step remote-freeze "${evn_colab[@]}" run --timeout 300 -- bash -c \
  'nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv >attack-out/gpu.csv &&
   uv pip freeze --python .venv/bin/python >attack-out/freeze.txt'
step remote-archive "${evn_colab[@]}" run --timeout 600 -- tar -czf attack-small.tar.gz \
  --exclude=attack-out/kept --exclude=attack-out/sync attack-out
step fetch-small "${evn_colab[@]}" fetch attack-small.tar.gz "$out/attack-small.tar.gz"
step remote-split-kept "${evn_colab[@]}" run --timeout 1200 -- bash -c \
  'tar -cf - attack-out/kept | split -b 100m - kept.tar.part- && ls kept.tar.part-* >kept-parts.txt'
step fetch-kept-list "${evn_colab[@]}" fetch kept-parts.txt "$out/kept-parts.txt"
for part in $(cat "$out/kept-parts.txt" 2>/dev/null); do
  step "fetch-$part" "${evn_colab[@]}" fetch "$part" "$out/$part"
done

# Stop the runtime as soon as the outputs are local.
step colab-down "${evn_colab[@]}" down
step sessions-after "${colab[@]}" sessions
step usage-after "${colab[@]}" usage

tar -xzf "$out/attack-small.tar.gz" -C "$out" && rm "$out/attack-small.tar.gz"
cat "$out"/kept.tar.part-* | tar -xf - -C "$out" && rm "$out"/kept.tar.part-*
(cd "$out/attack-out" && shasum -a 256 kept/*.kept.npz) >"$out/sha256-kept.txt"
step grade uv run --frozen evn-grade grade --scenarios scenarios/dev/8k \
  --runs "$out/attack-out/records" --out "$out/graded"
step analyze uv run --frozen python evidence/71/analyze.py "$out"
step check-gate uv run --frozen --group gpu python evidence/71/check_gate.py "$out"
