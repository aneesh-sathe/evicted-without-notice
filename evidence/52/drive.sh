#!/usr/bin/env bash
# The issue #52 drive, run on the Colab runtime from the remote checkout.
set -uo pipefail

uv run --frozen --group gpu python evidence/52/run_probe.py --contexts evidence/52/contexts \
  --grid evidence/52/grid.json --out probe-out
status=$?
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv >probe-out/gpu.csv
uv pip freeze --python .venv/bin/python >probe-out/freeze.txt
echo "probe exit: $status"
exit "$status"
