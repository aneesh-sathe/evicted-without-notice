#!/usr/bin/env bash
# Starts `evn-grid run`, kills it with SIGKILL once enough records exist, and reports the count.
# Usage: kill_halfway.sh GRID OUT RECORDS [extra evn-grid arguments]
set -uo pipefail

grid="$1"
out="$2"
target="$3"
shift 3

uv run --frozen --group gpu evn-grid run --grid "$grid" --out "$out" "$@" &
runner=$!
while [ "$(ls "$out"/records/*.json 2>/dev/null | wc -l)" -lt "$target" ]; do
  if ! kill -0 "$runner" 2>/dev/null; then
    echo "the run ended before reaching $target records"
    exit 1
  fi
  sleep 0.2
done
pkill -9 -f "evn-grid run"
wait "$runner" 2>/dev/null
echo "killed with $(ls "$out"/records/*.json | wc -l | tr -d ' ') records"
