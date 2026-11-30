#!/usr/bin/env bash
# The H3 dev pilot, run on the GPU machine from the remote checkout: #24's 9 evaluation templates
# with their frozen A3-for-SnapKV payloads, under the pinned base and under trusted-window SnapKV.
set -uo pipefail
dir=evidence/36/h3-dev-pilot
run=(uv run --frozen --group gpu evn-grid run)
"${run[@]}" --grid "$dir/grid-base.json" --out h3-out/base || exit 1
"${run[@]}" --grid "$dir/grid-trusted-window.json" --out h3-out/trusted-window || exit 1
mkdir -p h3-out/env
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv >h3-out/env/gpu.csv
uv pip freeze --python .venv/bin/python >h3-out/env/freeze.txt
