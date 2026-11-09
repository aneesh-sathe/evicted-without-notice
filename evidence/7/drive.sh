#!/usr/bin/env bash
# The issue #7 drive, run on the Colab runtime from the remote checkout.
set -uo pipefail

failures=0
grid="configs/grids/margin-gate.json"
evn_grid() { uv run --frozen --group gpu evn-grid "$@"; }

echo "== the grid with sampling and margins"
evn_grid run --grid "$grid" --out margin-out/first || failures=$((failures + 1))
echo "== the same grid again, for seed reproducibility"
evn_grid run --grid "$grid" --out margin-out/second || failures=$((failures + 1))
if diff -r margin-out/first/records margin-out/second/records >margin-out/rerun-diff.txt; then
  echo "diff is empty" | tee margin-out/rerun-diff.txt
else
  failures=$((failures + 1))
fi
echo "== margin must-fail and token checks"
uv run --frozen --group gpu python evidence/7/margin_checks.py margin-out/margin-checks.json ||
  failures=$((failures + 1))

echo "drive failures: $failures"
exit "$failures"
