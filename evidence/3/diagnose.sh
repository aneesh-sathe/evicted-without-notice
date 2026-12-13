#!/usr/bin/env bash
# Runs diagnose_divergence.py on a fresh Colab A100 runtime, fetches the report and stops the runtime.
set -uo pipefail

out="${1:-evidence/3/diagnosis}"
session="${EVN_GATE_SESSION:-evn-diagnose-3}"
mkdir -p "$out"

stop_runtime() { uv run --frozen --group colab evn-colab -s "$session" down >/dev/null 2>&1 || true; }
trap stop_runtime EXIT

git rev-parse HEAD >"$out/commit.txt"
uv run --frozen --group colab evn-colab -s "$session" up --gpu A100 >"$out/colab-up.txt" 2>&1
uv run --frozen --group colab evn-colab -s "$session" run -- uv run --frozen --group gpu python evidence/3/diagnose_divergence.py --out divergence.json 2>&1 | tee "$out/diagnose.txt"
uv run --frozen --group colab evn-colab -s "$session" fetch divergence.json "$out/divergence.json"
uv run --frozen --group colab evn-colab -s "$session" down
uv run --frozen --group colab colab sessions | tee "$out/sessions-after.txt"
