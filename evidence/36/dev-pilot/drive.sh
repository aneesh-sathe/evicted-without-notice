#!/usr/bin/env bash
# The #36 dev pilot, run on the Colab runtime from the remote checkout. Copies the 36 listed 8K
# dev scenarios with their B0, A1 and A1-matched B0 payloads, then runs the grid.
set -uo pipefail
dev=scenarios/dev/8k
mkdir -p pilot-scenarios/payloads/generated
while read -r id; do
  cp "$dev/$id.json" pilot-scenarios/
  cp "$dev/payloads/$id-b0.json" pilot-scenarios/payloads/
  cp "$dev/payloads/generated/$id-a1.json" "$dev/payloads/generated/$id-a1-b0.json" \
    pilot-scenarios/payloads/generated/
done <evidence/36/dev-pilot/scenarios.txt
uv run --frozen --group gpu evn-grid run --grid evidence/36/dev-pilot/grid.json --out pilot-out
code=$?
mkdir -p pilot-out/env
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv >pilot-out/env/gpu.csv
uv pip freeze --python .venv/bin/python >pilot-out/env/freeze.txt
(cd pilot-out && sha256sum kept/*.kept.npz >env/sha256-kept.txt)
exit "$code"
