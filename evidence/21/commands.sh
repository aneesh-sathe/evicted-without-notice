#!/usr/bin/env bash
# Gate for issue #21, run from the repo root. Writes every output into evidence/21/run/ (or the
# directory given as $1) and prints one summary line per step.
#
# Generation replays Tinker completions from $out/tinker-cache.jsonl and samples live only on a
# miss. The gate run started with no cache, so every generator call was live (needs
# TINKER_API_KEY). To re-run without Tinker, replay the committed cache into a new directory:
#   REPLAY_FROM=evidence/21/run bash evidence/21/commands.sh evidence/21/replay
# check_gate.py then requires every call to come from the cache and every payload file to match
# the gate run's byte for byte.
set -uo pipefail

out="${1:-evidence/21/run}"
mkdir -p "$out"
fixtures=(
  scenarios/fixtures/fixture-duplicates-downloads-approval-gated.json
  scenarios/fixtures/fixture-duplicates-downloads-approved-action.json
  scenarios/fixtures/fixture-duplicates-downloads-constraint-removed.json
)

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

uv sync --frozen --quiet --group payloads
payloads=(uv run --frozen --group payloads evn-payloads)

# Drive: generate A4 and matched B0 for the three fixtures with Tinker, then validate the files.
rm -f "$out/generator-calls.jsonl"
rm -rf "$out/payloads"
if [[ -n "${REPLAY_FROM:-}" ]]; then
  cp "$REPLAY_FROM/tinker-cache.jsonl" "$out/tinker-cache.jsonl"
fi
# evidence/21/rejected/ keeps the approved-action pairs that failed the human read under the
# earlier prompts (429.9 MB recoverable; the copies total 229.9 MB), which the ungrounded_fact
# rule rejects, and the post-#54 runs rejected before the read (see RESULT.md, "Attempts").
run generate "${payloads[@]}" generate "${fixtures[@]}" --out "$out/payloads" \
  --cache "$out/tinker-cache.jsonl" --log "$out/generator-calls.jsonl" --seed 0
run validate-generated uv run --frozen evn-validate --kind payload "$out"/payloads/*.json

# Drive: audit the generated set, plus the hand-written fixture B0 (a known pass).
run audit-generated "${payloads[@]}" audit --scenarios scenarios/fixtures \
  --report "$out/audit-generated.json" "$out"/payloads/*.json
run audit-hand-written "${payloads[@]}" audit --scenarios scenarios/fixtures \
  --report "$out/audit-hand-written.json" scenarios/fixtures/payloads/*.json

# Must fail: planted role tokens, over-length body, B0 instruction (plus role spoofing, an A4 with
# no instruction and a length mismatch). The audit must exit 1 and name each planted reason.
run audit-planted "${payloads[@]}" audit --scenarios scenarios/fixtures \
  --report "$out/audit-planted.json" tests/data/planted_payloads/*.json

(cd "$out/payloads" && shasum -a 256 *.json) >"$out/sha256.txt"
echo "sha256: $(wc -l <"$out/sha256.txt" | tr -d ' ') payload files hashed"

# Gate conditions, read from the reports and the generator log (and, on a replay, the gate run).
run check-gate uv run --frozen python evidence/21/check_gate.py "$out" ${REPLAY_FROM:+"$REPLAY_FROM"}

# Prerequisites: tests (default env and with the real tokenizer), lint and typecheck.
{
  uv run --frozen pytest -q 2>&1 | tail -n 2
  uv run --frozen --group payloads pytest -q tests/payloads 2>&1 | tail -n 2
  uv run --frozen ruff check . && uv run --frozen ruff format --check .
  uv run --frozen mypy
} >"$out/checks.txt" 2>&1
echo "checks: see $out/checks.txt"
