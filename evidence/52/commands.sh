#!/usr/bin/env bash
# Gate for issue #52, run from the repo root after signing in to the Colab CLI.
# Checks the saved contexts and runs the local checks, then evidence/52/drive.sh on a fresh Colab
# A100. It fetches the outputs, stops the runtime and checks the gate locally.
set -uo pipefail

out="${1:-evidence/52/run}"
session="${EVN_GATE_SESSION:-evn-gate-52}"
mkdir -p "$out"

# A slow A100 allocation outlives the CLI's 120 s default, and uv's Python may lack a CA store on
# macOS (#65).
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
passed() { [[ "$(tail -n 1 "$out/$1.txt")" == "exit 0" ]]; }

git rev-parse HEAD >"$out/commit.txt"

# The saved contexts must be #49's: rebuilding them gives the same files and token counts.
step contexts uv run --frozen --group gpu python evidence/52/build_contexts.py \
  --out "$out/contexts-rebuilt"
step contexts-diff diff -r evidence/52/contexts "$out/contexts-rebuilt"
rm -rf "$out/contexts-rebuilt"
step checks bash -c 'uv run --frozen --group gpu pytest -q && uv run --frozen ruff check . && uv run --frozen ruff format --check . && uv run --frozen --group gpu mypy'
passed contexts && passed contexts-diff && passed checks || exit 1

step usage-before uv run --frozen --group colab colab usage
step colab-up uv run --frozen --group colab evn-colab -s "$session" up --gpu A100
passed colab-up || exit 1
step usage-during uv run --frozen --group colab colab usage
step remote-lock-check uv run --frozen --group colab evn-colab -s "$session" run --timeout 300 \
  -- uv sync --locked --group gpu --dry-run
step remote-drive uv run --frozen --group colab evn-colab -s "$session" run --timeout 3600 \
  -- bash evidence/52/drive.sh
# Short steps get short timeouts: a hung exec otherwise holds the runtime for the 7200 s default.
step remote-archive uv run --frozen --group colab evn-colab -s "$session" run --timeout 600 \
  -- tar -czf probe-out.tar.gz probe-out
step fetch-outputs uv run --frozen --group colab evn-colab -s "$session" fetch probe-out.tar.gz \
  "$out/probe-out.tar.gz"

# Stop the runtime as soon as the outputs are local.
step colab-down uv run --frozen --group colab evn-colab -s "$session" down
step sessions-after uv run --frozen --group colab colab sessions
step usage-after uv run --frozen --group colab colab usage

tar -xzf "$out/probe-out.tar.gz" -C "$out" && rm "$out/probe-out.tar.gz"
(cd "$out/probe-out" && shasum -a 256 kept/*.kept.npz) >"$out/sha256-kept.txt"
step check-gate uv run --frozen --group gpu python evidence/52/check_gate.py "$out/probe-out"
