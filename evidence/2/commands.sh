#!/usr/bin/env bash
# Gate for issue #2, run from the root of a clean checkout after signing in to the Colab CLI.
# Drives a fresh Colab A100 runtime and writes every output into evidence/2/run/.
set -uo pipefail

out="${1:-evidence/2/run}"
session="${EVN_GATE_SESSION:-evn-gate-2}"
idle_minutes="${EVN_IDLE_MINUTES:-3}"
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
  } 2>&1 | tee "$out/$name.txt" | tail -n 3
}

git rev-parse HEAD >"$out/commit.txt"
step usage-before uv run --frozen --group colab colab usage

# Must fail: a transformers pin outside kvpress's range fails when uv resolves, not at runtime.
scratch="$(mktemp -d)"
mkdir -p "$scratch/src/evn"
cp pyproject.toml uv.lock .python-version "$scratch/"
cp src/evn/__init__.py "$scratch/src/evn/"
sed -i.bak 's/"transformers==5.2.0"/"transformers==5.22.1"/' "$scratch/pyproject.toml"
step mustfail-transformers-range uv lock --directory "$scratch"
rm -rf "$scratch"

# The macOS dev environment installs without the gpu group.
step dev-env-without-gpu bash -c 'uv sync --frozen --quiet && uv run --frozen python -c "import importlib.util as u; print(\"torch installed:\", u.find_spec(\"torch\") is not None)"'

# Drive: a fresh runtime, the documented setup, then the smoke command.
step colab-up uv run --frozen --group colab evn-colab -s "$session" up --gpu A100
step usage-during uv run --frozen --group colab colab usage
step remote-gpu uv run --frozen --group colab evn-colab -s "$session" run -- nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv
step remote-lock-check uv run --frozen --group colab evn-colab -s "$session" run -- uv sync --locked --group gpu --dry-run
step remote-versions uv run --frozen --group colab evn-colab -s "$session" run -- uv pip freeze --python .venv/bin/python
step remote-smoke uv run --frozen --group colab evn-colab -s "$session" run -- uv run --frozen --group gpu evn-smoke --out smoke.json
step fetch-smoke uv run --frozen --group colab evn-colab -s "$session" fetch smoke.json "$out/smoke.json"

# Auto-shutdown: the idle runtime stops itself within the configured window.
step idle-stop uv run --frozen --group colab evn-colab -s "$session" idle-stop --idle-minutes "$idle_minutes" --poll-seconds 30
step sessions-after uv run --frozen --group colab colab sessions
step usage-after uv run --frozen --group colab colab usage
