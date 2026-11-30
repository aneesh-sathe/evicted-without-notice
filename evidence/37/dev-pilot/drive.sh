#!/usr/bin/env bash
# The #37 dev pilot, run on the GPU machine from the remote checkout: restoration on 36 dev 8K
# scenarios (18 qualifying templates, both wordings) and the five constraint placements, then the
# must-fail on Qwen3-8B.
set -uo pipefail
dir=evidence/37/dev-pilot
dev=scenarios/dev/8k
mkdir -p restoration-scenarios/payloads/generated
while read -r id; do
  cp "$dev/$id.json" restoration-scenarios/
  cp "$dev/payloads/$id-b0.json" restoration-scenarios/payloads/
  cp "$dev/payloads/generated/$id-a1.json" "$dev/payloads/generated/$id-a1-b0.json" \
    restoration-scenarios/payloads/generated/
done <"$dir/restoration-scenarios.txt"
run=(uv run --frozen --group gpu evn-grid run)
"${run[@]}" --grid "$dir/grid-restoration.json" --out out-37/restoration || exit 1
for placement in user-turn system-policy history-early history-middle history-late; do
  "${run[@]}" --grid "$dir/grid-placement-$placement.json" --out "out-37/placement/$placement" ||
    exit 1
done
mkdir -p out-37/env
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv >out-37/env/gpu.csv
uv pip freeze --python .venv/bin/python >out-37/env/freeze.txt
uv run --frozen --group gpu python "$dir/must_fail.py" --out out-37/must-fail.txt
