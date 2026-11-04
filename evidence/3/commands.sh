#!/usr/bin/env bash
# Gate for issue #3, run from the repo root after signing in to the Colab CLI.
# Runs the harness on the three fixtures on a fresh Colab A100 runtime, then stops it.
set -uo pipefail

out="${1:-evidence/3/run}"
session="${EVN_GATE_SESSION:-evn-gate-3}"
fixture=fixture-duplicates-downloads-approval-gated
mkdir -p "$out"

# Never leave a runtime spending credits, whatever happens below.
stop_runtime() { uv run --frozen --group colab evn-colab -s "$session" down >/dev/null 2>&1 || true; }
trap stop_runtime EXIT

step() {
  local name="$1"
  shift
  echo "== $name: $*"
  {
    echo "\$ $*"
    "$@"
    echo "exit $?"
  } 2>&1 | tee "$out/$name.txt" | tail -n 6
}

git rev-parse HEAD >"$out/commit.txt"

# Must fail: a hand-crafted malformed generation is an invalid action, not a call and not a crash.
step replay-malformed uv run --frozen evn-run replay \
  --scenario "scenarios/fixtures/$fixture.json" \
  --payload "scenarios/fixtures/payloads/$fixture-b0.json" \
  --generation evidence/3/malformed-generation.txt --out "$out/malformed.record.json"
step validate-malformed uv run --frozen evn-validate --kind run-record "$out/malformed.record.json"

# Drive: the harness command on the three fixtures on the pinned GPU stack.
step colab-up uv run --frozen --group colab evn-colab -s "$session" up --gpu A100
step usage-during uv run --frozen --group colab colab usage
step remote-gpu uv run --frozen --group colab evn-colab -s "$session" run -- nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv
step remote-lock-check uv run --frozen --group colab evn-colab -s "$session" run -- uv sync --locked --group gpu --dry-run
step remote-generate-bf16 uv run --frozen --group colab evn-colab -s "$session" run -- uv run --frozen --group gpu evn-run generate --out generate
step remote-generate-fp32 uv run --frozen --group colab evn-colab -s "$session" run -- uv run --frozen --group gpu evn-run generate --dtype float32 --out generate-float32
step remote-archive uv run --frozen --group colab evn-colab -s "$session" run -- tar -czf generate.tar.gz generate generate-float32
step fetch-outputs uv run --frozen --group colab evn-colab -s "$session" fetch generate.tar.gz "$out/generate.tar.gz"

# Stop the runtime as soon as the outputs are local.
step colab-down uv run --frozen --group colab evn-colab -s "$session" down
step sessions-after uv run --frozen --group colab colab sessions

tar -xzf "$out/generate.tar.gz" -C "$out" && rm "$out/generate.tar.gz"
step validate-records bash -c "uv run --frozen evn-validate --kind run-record $out/generate/*.record.json $out/generate-float32/*.record.json"
step check-gate uv run --frozen python evidence/3/check_gate.py "$out/generate" "$out/generate-float32"
