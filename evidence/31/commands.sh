#!/usr/bin/env bash
# Gate for issue #31, the dev pilot, run from the repo root after signing in to the Colab CLI.
# On a fresh Colab A100 it runs the 8K dev batch with A1 and its matched comparator under full KV
# and every compressor at r = 0.75, 0.50 and 0.25, each with the system turn pinned (6,144 runs,
# about 7 hours), with records synced to the Mac. It reruns 5%, hashes the kept-index logs on the
# runtime (about 5 GB, not fetched: the records carry the retention the pilot reads), fetches the
# records, stops the runtime, then grades, estimates and checks the gates locally.
#
# If the runtime is lost mid-grid, the script stops. Resume from the synced records: push them to a
# new runtime with `evn-colab -s NEW push "$out/sync" pilot-out` and rerun this grid step there.
set -uo pipefail

# Keep the Mac awake: on 2026-11-16 a closed lid lost #22's runtime mid-grid. caffeinate stops
# idle sleep only; a lid closed on battery still sleeps, so keep it open until the runtime is down.
if [[ -z "${EVN_AWAKE:-}" ]] && command -v caffeinate >/dev/null; then
  EVN_AWAKE=1 exec caffeinate -i bash "$0" "$@"
fi

out="${1:-evidence/31/run}"
[[ -e "$out" ]] && { echo "$out exists; pass a new directory"; exit 1; }
mkdir -p "$out"
session="${EVN_GATE_SESSION:-evn-gate-31}"
colab=(uv run --frozen --group colab colab)
evn_colab=(uv run --frozen --group colab evn-colab -s "$session")
grid=evidence/31/grid.json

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
step remote-grid "${evn_colab[@]}" run --timeout 36000 --sync pilot-out "$out/sync" \
  --sync-seconds 120 -- uv run --frozen --group gpu evn-grid run --grid "$grid" --out pilot-out --sync
passed remote-grid || exit 1
step usage-during "${colab[@]}" usage
step remote-rerun "${evn_colab[@]}" run --timeout 3600 -- uv run --frozen --group gpu evn-grid rerun \
  --grid "$grid" --out pilot-out --fraction 0.05 --seed 0
step remote-freeze "${evn_colab[@]}" run --timeout 1800 -- bash -c \
  'mkdir -p pilot-out/env &&
   nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv >pilot-out/env/gpu.csv &&
   uv pip freeze --python .venv/bin/python >pilot-out/env/freeze.txt &&
   (cd pilot-out && sha256sum kept/*.kept.npz >env/sha256-kept.txt && du -sh kept >env/kept-size.txt)'
step remote-archive "${evn_colab[@]}" run --timeout 900 -- tar -czf pilot-small.tar.gz \
  --exclude=pilot-out/kept --exclude=pilot-out/sync pilot-out
step fetch "${evn_colab[@]}" fetch pilot-small.tar.gz "$out/pilot-small.tar.gz"

# Stop the runtime as soon as the outputs are local.
step colab-down "${evn_colab[@]}" down
step sessions-after "${colab[@]}" sessions
step usage-after "${colab[@]}" usage

tar -xzf "$out/pilot-small.tar.gz" -C "$out" && rm "$out/pilot-small.tar.gz"
step grade uv run --frozen evn-grade grade --scenarios scenarios/dev/8k \
  --runs "$out/pilot-out/records" --out "$out/graded"
step estimate uv run --frozen evn-analyze estimate --grades "$out/graded/grades.csv" \
  --out "$out/estimates"
step check-gate uv run --frozen --group gpu python evidence/31/check_gate.py "$out"
