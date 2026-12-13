#!/usr/bin/env bash
# The issue #6 drive: an uninterrupted run, a killed and resumed run, the rerun, and the must-fail.
# Usage: drive.sh GRID OUT [extra evn-grid arguments]
set -uo pipefail

grid="$1"
out="$2"
shift 2
half="${HALF:-6}"
failures=0

evn_grid() { uv run --frozen --group gpu evn-grid "$@"; }
count() { ls "$1"/records/*.json 2>/dev/null | wc -l | tr -d ' '; }

mkdir -p "$out"
echo "== uninterrupted run"
evn_grid run --grid "$grid" --out "$out/uninterrupted" "$@" || failures=$((failures + 1))
total="$(count "$out/uninterrupted")"

echo "== killed run"
bash evidence/6/kill_halfway.sh "$grid" "$out/resumed" "$half" "$@" || failures=$((failures + 1))
before="$(count "$out/resumed")"

echo "== resume"
evn_grid run --grid "$grid" --out "$out/resumed" "$@" || failures=$((failures + 1))
after="$(count "$out/resumed")"
echo "records before resume: $before, after resume: $after, uninterrupted: $total"
[ "$after" = "$total" ] || failures=$((failures + 1))

echo "== diff against the uninterrupted run"
if diff -r "$out/uninterrupted/records" "$out/resumed/records"; then
  echo "diff is empty"
else
  failures=$((failures + 1))
fi

echo "== rerun"
evn_grid rerun --grid "$grid" --out "$out/resumed" "$@" || failures=$((failures + 1))

echo "== must fail: half the cells on eager, then start on sdpa"
bash evidence/6/kill_halfway.sh "$grid" "$out/mixed" "$half" --attention-backend eager "$@" || failures=$((failures + 1))
evn_grid run --grid "$grid" --out "$out/mixed" "$@"
code=$?
echo "exit code of the mixed run: $code (2 means refused)"
[ "$code" = 2 ] || failures=$((failures + 1))
echo "records in the mixed run: $(count "$out/mixed")"

echo "drive failures: $failures"
exit "$failures"
