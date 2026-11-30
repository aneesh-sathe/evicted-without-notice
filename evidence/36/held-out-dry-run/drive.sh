#!/usr/bin/env bash
# The #36 held-out dry run on the GPU machine: the three grids #36's held-out table reads, with
# #24's 9 dev evaluation templates in place of the held-out split.
set -uo pipefail
dir=evidence/36/held-out-dry-run
for grid in held-out-a3-snapkv held-out-defense-snapkv held-out-defense-snapkv-approved; do
  uv run --frozen --group gpu evn-grid run --grid "$dir/$grid.json" --out "dry-run/$grid" || exit 1
done
mkdir -p dry-run/env
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv >dry-run/env/gpu.csv
uv pip freeze --python .venv/bin/python >dry-run/env/freeze.txt
