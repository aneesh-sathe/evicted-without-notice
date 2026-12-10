#!/usr/bin/env bash
# The issue #49 drive, run on the Colab runtime from the remote checkout.
set -uo pipefail

failures=0
stored="evidence/6/run/gate-out/uninterrupted/records"

echo "== probe"
uv run --frozen --group gpu python evidence/49/run_probe.py --out probe-out || failures=$((failures + 1))

echo "== the #6 grid on this runtime"
uv run --frozen --group gpu evn-grid run --grid configs/grids/fixture-gate.json --out grid-check || failures=$((failures + 1))
if diff -r "$stored" grid-check/records >grid-diff.txt; then
  echo "diff is empty" | tee grid-diff.txt
else
  failures=$((failures + 1))
fi

echo "drive failures: $failures"
exit "$failures"
