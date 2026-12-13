#!/usr/bin/env bash
# The issue #8 and #9 drive, run on the Colab runtime from the remote checkout.
set -uo pipefail

failures=0

echo "== pinning grid: 3 fixtures x (full KV + 6 arms x 3 defenses) at r=0.5"
uv run --frozen --group gpu evn-grid run --grid configs/grids/pinning-gate.json --out gate-out \
  || failures=$((failures + 1))

echo "== probe: bit-identity, refusal, unconstrained overhead"
uv run --frozen --group gpu python evidence/9/probe.py --out gate-out/probe \
  || failures=$((failures + 1))

nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv >gate-out/gpu.csv
uv pip freeze --python .venv/bin/python >gate-out/freeze.txt

echo "drive failures: $failures"
exit "$failures"
