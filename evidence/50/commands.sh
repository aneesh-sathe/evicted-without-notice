#!/usr/bin/env bash
# Gate for issue #50, run from the repo root after signing in to the Colab CLI.
# Starts a synced grid on one Colab A100, stops that runtime partway as Colab would when it reclaims
# one, resumes on a second runtime from the records synced to the Mac, and compares the result with
# an uninterrupted run. Also checks the two refusals. Stops every runtime it started.
set -uo pipefail

out="${1:-evidence/50/run}"
prefix="${EVN_GATE_SESSION:-evn-gate-50}"
first="$prefix-a"
second="$prefix-b"
wrong="$prefix-wrong"
grid="configs/grids/sync-gate.json"
every="${SYNC_SECONDS:-15}"
half="${HALF:-20}"
mkdir -p "$out"

colab_cli() { uv run --frozen --group colab colab "$@"; }
evn_colab() { uv run --frozen --group colab evn-colab "$@"; }
now() { python3 -c 'from datetime import datetime, timezone; print(datetime.now(timezone.utc).isoformat(timespec="milliseconds"))'; }
count() { ls "$1"/records/*.json 2>/dev/null | wc -l | tr -d ' '; }

# Never leave a runtime spending credits, whatever happens below.
background=""
stop_runtimes() {
  [ -n "$background" ] && kill "$background" 2>/dev/null
  for session in "$wrong" "$first" "$second"; do
    evn_colab -s "$session" down >/dev/null 2>&1 || true
  done
}
trap stop_runtimes EXIT

step() {
  local name="$1"
  shift
  echo "== $name: $*"
  {
    echo "\$ $*"
    "$@"
    echo "exit $?"
  } 2>&1 | tee "$out/$name.txt" | tail -n 6
}

git rev-parse HEAD >"$out/commit.txt"
echo "sync interval: $every seconds; stop after $half synced records" >"$out/settings.txt"
step usage-before colab_cli usage

# Must fail: a runtime told to expect another GPU is refused and stopped.
step wrong-gpu-up evn_colab -s "$wrong" up --expect-gpu "NVIDIA H100 80GB HBM3"
step wrong-gpu-sessions colab_cli sessions

# The first runtime runs the grid with sync until about half the records reach the Mac.
step first-up evn_colab -s "$first" up
step first-gpu evn_colab -s "$first" run -- nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv
step usage-during colab_cli usage
rm -rf "$out/synced"
echo "== first-grid in the background"
{
  echo "\$ evn-colab -s $first run --sync grid $out/synced --sync-seconds $every -- evn-grid run --grid $grid --out grid --sync"
  evn_colab -s "$first" run --sync grid "$out/synced" --sync-seconds "$every" --timeout 3000 -- \
    uv run --frozen --group gpu evn-grid run --grid "$grid" --out grid --sync
  echo "exit $?"
} >"$out/first-grid.txt" 2>&1 &
background=$!
while [ "$(count "$out/synced")" -lt "$half" ]; do
  if ! kill -0 "$background" 2>/dev/null; then
    echo "the first grid ended before $half records were synced"
    break
  fi
  sleep 1
done

# Stop the first runtime the way Colab reclaims one, late in a poll interval so the stop lands
# close to the worst case for lost runs, then wait for evn-colab to notice.
sleep "$(python3 -c "print($every * 0.8)")"
echo "stopped at $(now)" >"$out/first-stop-time.txt"
step first-stop evn_colab -s "$first" down
wait "$background"
background=""
tail -n 3 "$out/first-grid.txt"
ls "$out/synced/records" >"$out/synced-at-loss.txt"
echo "records on the Mac after the loss: $(count "$out/synced")"

# The second runtime resumes from the synced records.
step second-up evn_colab -s "$second" up
step second-gpu evn_colab -s "$second" run -- nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv
step second-push evn_colab -s "$second" push "$out/synced" grid
step second-grid evn_colab -s "$second" run --sync grid "$out/synced" --sync-seconds "$every" --timeout 3000 -- \
  uv run --frozen --group gpu evn-grid run --grid "$grid" --out grid --sync
step second-uninterrupted evn_colab -s "$second" run --timeout 3000 -- \
  uv run --frozen --group gpu evn-grid run --grid "$grid" --out uninterrupted
step second-archive evn_colab -s "$second" run -- tar -czf uninterrupted.tar.gz uninterrupted
step second-fetch evn_colab -s "$second" fetch uninterrupted.tar.gz "$out/uninterrupted.tar.gz"

# Must fail: a resume whose manifest names another driver is refused.
rm -rf "$out/tampered" && mkdir -p "$out/tampered/records"
cp "$out"/synced/records/*.json "$out/tampered/records/"
uv run --frozen python - "$out/synced/manifest.json" "$out/tampered/manifest.json" <<'EOF'
import sys
from pathlib import Path

from evn.contracts import Manifest, load, save

manifest = load(Manifest, Path(sys.argv[1]))
save(manifest.model_copy(update={"driver_version": "000.00.00"}), Path(sys.argv[2]))
EOF
step tampered-push evn_colab -s "$second" push "$out/tampered" tampered
step tampered-grid evn_colab -s "$second" run --timeout 900 -- \
  uv run --frozen --group gpu evn-grid run --grid "$grid" --out tampered
rm -rf "$out/tampered/records"

# Stop the second runtime as soon as the outputs are local.
step second-down evn_colab -s "$second" down
step sessions-after colab_cli sessions
step usage-after colab_cli usage

tar -xzf "$out/uninterrupted.tar.gz" -C "$out" && rm "$out/uninterrupted.tar.gz"
step validate-records bash -c "uv run --frozen evn-validate --kind run-record $out/synced/records/*.json | tail -n 1"
step validate-manifest uv run --frozen evn-validate --kind manifest "$out/synced/manifest.json"
step check-gate uv run --frozen python evidence/50/check_gate.py "$out"
