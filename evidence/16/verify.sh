#!/usr/bin/env bash
set -euo pipefail

python_cmd="${PYTHON:-python}"
split=evidence/16/split.py
scratch="$(mktemp -d)"

"$python_cmd" "$split" check
"$python_cmd" "$split" hashes --verify
"$python_cmd" "$split" plant --out "$scratch/dev-plant"
set +e
"$python_cmd" "$split" check --dev scenarios/dev/4k scenarios/dev/8k "$scratch/dev-plant"
code=$?
set -e
if [ "$code" -ne 1 ]; then
    echo "Expected planted overlap to fail with status 1, got $code"
    exit 1
fi
echo "Planted overlap rejected with status $code"
