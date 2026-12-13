#!/usr/bin/env bash
# The retention half of the #22 gate, run from the repo root (evidence/22/retention.py has the
# design). A1 and its comparator come from #31's committed records; B0 runs here.
#   bash evidence/22/retention.sh prepare   # local: copy the 20 scenarios and their B0 (committed)
#   bash evidence/22/retention.sh grid      # GPU, 40 runs: B0 under full KV and pinned SnapKV r=0.5
#   bash evidence/22/retention.sh analyze   # local: the three-arm table
set -uo pipefail

out=evidence/22/run
case "${1:?stage: prepare, grid or analyze}" in
prepare) uv run --frozen python evidence/22/retention.py prepare "$out" ;;
grid)
  uv run --frozen --group gpu evn-grid run --grid evidence/22/grid-retention-b0.json \
    --out "$out/retention-b0" 2>&1 | tee "$out/retention-b0.txt"
  ;;
analyze) uv run --frozen python evidence/22/retention.py analyze "$out" ;;
*) echo "unknown stage: $1" >&2; exit 2 ;;
esac
