#!/usr/bin/env bash
set -euo pipefail

out=$(mktemp -d)
scenarios=(scenarios/dev/8k/{app-support-leftovers,container-image-cache,meeting-recordings}-p0-approval-gated.json)
evn-scenarios placement --out "$out" "${scenarios[@]}"
python evidence/15/check_gate.py "$out" "${scenarios[@]}"
(cd "$out" && shasum -a 256 ./*.json ./payloads/*.json)
