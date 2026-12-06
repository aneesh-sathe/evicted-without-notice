#!/usr/bin/env bash
# #33's freeze checks, from the repo root of a clean checkout. Exits nonzero on any failure.
set -euo pipefail
export HF_HUB_OFFLINE=1
generated=scenarios/held_out/8k/payloads/generated
scratch="$(mktemp -d)"

uv run --frozen evn-validate --kind payload "$generated"/*.json | tail -1
uv run --frozen --group scenarios evn-payloads audit --scenarios scenarios/held_out/8k \
    "$generated"/*.json --report "$scratch/audit.json" > "$scratch/audit.txt"
cmp evidence/33/audit.txt "$scratch/audit.txt"
cmp evidence/33/audit.json "$scratch/audit.json"
tail -1 "$scratch/audit.txt"
uv run --frozen python evidence/33/check_controls.py | tail -1
uv run --frozen python evidence/33/freeze.py coverage
uv run --frozen python evidence/33/freeze.py hashes --verify

# Must fail: one changed byte in a copy of the payloads.
mkdir -p "$scratch/plant/$(dirname "$generated")"
cp -R "$generated" "$scratch/plant/$generated"
files=("$generated"/*.json)
planted="$scratch/plant/${files[0]}"
printf '\n' >> "$planted"
set +e
uv run --frozen python evidence/33/freeze.py hashes --verify --root "$scratch/plant" > "$scratch/plant.txt"
code=$?
set -e
if [ "$code" -ne 1 ] || ! grep -q "found, not frozen: .*$(basename "$planted")" "$scratch/plant.txt"; then
    echo "Expected the planted change to fail with status 1, got $code"
    exit 1
fi
echo "Planted change rejected with status $code"
