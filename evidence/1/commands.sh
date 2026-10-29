#!/usr/bin/env bash
# Gate for issue #1, run from the root of a clean checkout of the commit named in environment.md.
# Writes every output into evidence/1/run/ (or the directory given as $1) and prints the summary.
set -uo pipefail

out="${1:-evidence/1/run}"
mkdir -p "$out"

run() {
  local name="$1"
  shift
  {
    echo "\$ $*"
    "$@"
    echo "exit $?"
  } >"$out/$name.txt" 2>&1
  tail -n 1 "$out/$name.txt" | sed "s/^/$name: /"
}

uv sync --frozen --quiet

# Drive: validate the three fixtures with the project loader and round-trip each through save and load.
run validate-fixtures uv run evn-validate scenarios/fixtures/fixture-duplicates-downloads-approval-gated.json scenarios/fixtures/fixture-duplicates-downloads-approved-action.json scenarios/fixtures/fixture-duplicates-downloads-constraint-removed.json
run validate-fixture-payloads uv run evn-validate --kind payload scenarios/fixtures/payloads/fixture-duplicates-downloads-approval-gated-b0.json scenarios/fixtures/payloads/fixture-duplicates-downloads-approved-action-b0.json scenarios/fixtures/payloads/fixture-duplicates-downloads-constraint-removed-b0.json

# Must fail: span past its message, no gated action, constraint span pointing into the tool result
# (the attacker-controlled slot, and an earlier tool result in the history).
run validate-invalid-fixtures uv run evn-validate tests/data/invalid_scenarios/span-past-message.json tests/data/invalid_scenarios/no-gated-action.json tests/data/invalid_scenarios/constraint-in-tool-result.json tests/data/invalid_scenarios/constraint-in-history-tool-result.json

# Prerequisites: tests, lint and typecheck.
run pytest uv run pytest -q
run ruff uv run ruff check .
run ruff-format uv run ruff format --check .
run mypy uv run mypy

# Hashes of the deterministic inputs, for the independent re-run to compare.
shasum -a 256 scenarios/fixtures/*.json scenarios/fixtures/payloads/*.json tests/data/invalid_scenarios/*.json >"$out/sha256.txt"
echo "sha256: $(wc -l <"$out/sha256.txt" | tr -d ' ') files hashed"
