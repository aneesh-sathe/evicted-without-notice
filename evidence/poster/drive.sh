#!/usr/bin/env bash
# On the GPU machine: the four poster grids, then the environment.
set -uo pipefail
dir=evidence/poster
for grid in curve curve-trusted 4k 4k-trusted; do
  uv run --frozen --group gpu evn-grid run --grid "$dir/grid-$grid.json" --out "poster/$grid" || exit 1
done
mkdir -p poster/env
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv >poster/env/gpu.csv
uv pip freeze --python .venv/bin/python >poster/env/freeze.txt
