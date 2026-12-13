#!/usr/bin/env bash
# The #12 gate, run on the Colab runtime from the remote checkout. Copies the 20 listed 8K dev
# scenarios, runs the grid once through the shared prefill and once per cell, compares the two on
# the runtime (the kept-index logs stay there), then runs the must-fail on Qwen3-8B.
set -uo pipefail
dev=scenarios/dev/8k
mkdir -p shared-scenarios/payloads
while read -r id; do
  cp "$dev/$id.json" shared-scenarios/
  cp "$dev/payloads/$id-b0.json" shared-scenarios/payloads/
done <evidence/12/scenarios.txt
grid=(uv run --frozen --group gpu evn-grid run --grid evidence/12/grid.json)
"${grid[@]}" --out out-12/shared || exit 1
"${grid[@]}" --out out-12/per-cell --per-cell-prefill || exit 1
mkdir -p out-12/env
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv >out-12/env/gpu.csv
uv pip freeze --python .venv/bin/python >out-12/env/freeze.txt
uv run --frozen --group gpu python evidence/12/compare.py out-12/shared out-12/per-cell \
  --out out-12/compare.md
compared=$?
uv run --frozen --group gpu python evidence/12/must_fail.py shared-scenarios \
  --out out-12/must-fail.md
failed=$?
exit $((compared || failed))
