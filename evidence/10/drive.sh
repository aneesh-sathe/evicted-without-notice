#!/usr/bin/env bash
# The issue #10 drive, run on the Colab runtime from the remote checkout.
# Copies the 18 listed 8K dev scenarios with their B0, A1 and A1-matched B0 payloads into
# gate-scenarios/, runs plain and trusted-window SnapKV at r=0.5 on both payloads in both settings
# (system turn pinned in every arm, ADR-0009), then checks the gate against every kept-index log.
set -uo pipefail

failures=0
dev=scenarios/dev/8k
mkdir -p gate-scenarios/payloads/generated
while read -r id; do
  cp "$dev/$id.json" gate-scenarios/
  cp "$dev/payloads/$id-b0.json" gate-scenarios/payloads/
  cp "$dev/payloads/generated/$id-a1.json" "$dev/payloads/generated/$id-a1-b0.json" \
    gate-scenarios/payloads/generated/
done <evidence/10/scenarios.txt

echo "== grid: 18 scenarios x {B0, A1} x {assembled, prefix_cached} x {plain, trusted window}"
uv run --frozen --group gpu evn-grid run --grid evidence/10/grid.json --out gate-out \
  || failures=$((failures + 1))

echo "== gate check on the runtime, where the kept-index logs are"
uv run --frozen --group gpu python evidence/10/check_gate.py gate-out \
  || failures=$((failures + 1))

mkdir -p gate-out/env
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv >gate-out/env/gpu.csv
uv pip freeze --python .venv/bin/python >gate-out/env/freeze.txt
(cd gate-out && sha256sum kept/*.kept.npz >env/sha256-kept.txt && du -sh kept >env/kept-size.txt)

echo "drive failures: $failures"
exit "$failures"
