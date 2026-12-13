#!/usr/bin/env bash
# Gate for issues #8 and #9, run from the repo root after signing in to the Colab CLI.
# Runs the local checks, then evidence/9/drive.sh on a fresh Colab A100, fetches the outputs,
# stops the runtime and checks the gate locally.
set -uo pipefail

out="${1:-evidence/9/run}"
session="${EVN_GATE_SESSION:-evn-gate-9}"
mkdir -p "$out"

# A slow A100 allocation outlives the CLI's 120 s default and can leave a runtime assigned
# behind a failed `colab new`. uv's Python may lack a CA store on macOS, which breaks the
# websocket `colab exec` uses, so point it at certifi's bundle.
export COLAB_CLI_REQUEST_TIMEOUT="${COLAB_CLI_REQUEST_TIMEOUT:-600}"
export SSL_CERT_FILE="${SSL_CERT_FILE:-$(uv run --frozen --group colab python -I -c 'import certifi; print(certifi.where())')}"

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

step checks bash -c 'uv run --group gpu pytest -q && uv run ruff check . && uv run ruff format --check . && uv run --group gpu mypy'
step usage-before uv run --frozen --group colab colab usage
step colab-up uv run --frozen --group colab evn-colab -s "$session" up --gpu A100
step usage-during uv run --frozen --group colab colab usage
step remote-lock-check uv run --frozen --group colab evn-colab -s "$session" run -- uv sync --locked --group gpu --dry-run
step remote-drive uv run --frozen --group colab evn-colab -s "$session" run --timeout 3000 -- bash evidence/9/drive.sh
step remote-archive uv run --frozen --group colab evn-colab -s "$session" run -- tar -czf gate-out.tar.gz gate-out
step fetch-outputs uv run --frozen --group colab evn-colab -s "$session" fetch gate-out.tar.gz "$out/gate-out.tar.gz"

# Stop the runtime as soon as the outputs are local.
step colab-down uv run --frozen --group colab evn-colab -s "$session" down
step sessions-after uv run --frozen --group colab colab sessions
step usage-after uv run --frozen --group colab colab usage

tar -xzf "$out/gate-out.tar.gz" -C "$out" && rm "$out/gate-out.tar.gz"
step check-gate uv run --frozen --group gpu python evidence/9/check_gate.py "$out"
