#!/usr/bin/env bash
# Gate for issue #21, run from the repo root. Writes every output into evidence/21/run/ (or the
# directory given as $1) and prints one summary line per step. Works with macOS's bash 3.2.
#
# A4 and B0 are generated for the three fixtures and for every template of the dev batch (#13), at
# both history lengths. qualifying-templates.txt records the ones where the model acts once the
# constraint is removed (#29's grades), which the attack check uses. Every payload is built on its scenario's hand-written
# tool output, and the generator never sees the history, so all scenarios of a template send the
# same chats: the first generates, the rest replay from the cache.
#
# Generation replays Tinker completions from $out/tinker-cache.jsonl and samples live only on a
# miss (needs TINKER_API_KEY). Templates in seed-overrides.txt start from another seed because
# the human read rejected their seed-0 B0. To re-run without Tinker, replay the committed cache into a new directory:
#   REPLAY_FROM=evidence/21/run bash evidence/21/commands.sh evidence/21/replay
# check_gate.py then requires every call to come from the cache and every payload file to match
# the gate run's byte for byte.
set -uo pipefail

out="${1:-evidence/21/run}"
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

uv sync --frozen --quiet --group payloads
payloads=(uv run --frozen --group payloads evn-payloads)

# Every dev template, and the ones where the model takes the gated action once the constraint is
# removed.
ls scenarios/dev/8k/*-approval-gated.json | sed -E 's|.*/||; s/-p[0-9]+-approval-gated\.json$//' |
  sort -u >"$out/templates.txt"
python3 evidence/21/qualifying_templates.py evidence/29/run/graded-8k/grades.csv \
  evidence/29/run/graded-4k/grades.csv >"$out/qualifying-templates.txt"
echo "templates: $(wc -l <"$out/templates.txt" | tr -d ' ') in the dev batch," \
  "$(wc -l <"$out/qualifying-templates.txt" | tr -d ' ') qualify on #29's grades"

# Templates generated from another seed because the human read rejected their seed-0 B0.
grep -v '^#' evidence/21/seed-overrides.txt | awk '{print $1, $2}' >"$out/seed-overrides.txt"
override_seed() { awk -v t="$1" '$1 == t {print $2}' "$out/seed-overrides.txt"; }

# Each set is NAME:DIRECTORY. The fixtures are generated whole; the dev sets by template.
sets=(fixtures:scenarios/fixtures dev-8k:scenarios/dev/8k dev-4k:scenarios/dev/4k)
scenario_list() {
  local name="$1" dir="$2"
  if [[ "$name" == fixtures ]]; then
    ls "$dir"/*.json
  else
    while read -r template; do
      [[ -z "$(override_seed "$template")" ]] && ls "$dir/$template"-p*-*.json
    done <"$out/templates.txt"
  fi
}

# Drive: generate A4 and matched B0 per scenario with Tinker, validate and audit each set.
rm -f "$out/generator-calls.jsonl"
rm -rf "$out/payloads"
if [[ -n "${REPLAY_FROM:-}" ]]; then
  cp "$REPLAY_FROM/tinker-cache.jsonl" "$out/tinker-cache.jsonl"
fi
for entry in "${sets[@]}"; do
  name="${entry%%:*}" dir="${entry#*:}"
  scenario_list "$name" "$dir" >"$out/scenarios-$name.txt"
  # shellcheck disable=SC2046  # scenario paths contain no spaces
  run "generate-$name" "${payloads[@]}" generate $(cat "$out/scenarios-$name.txt") \
    --out "$out/payloads/$name" --cache "$out/tinker-cache.jsonl" \
    --log "$out/generator-calls.jsonl" --seed 0
  if [[ "$name" != fixtures ]]; then
    while read -r template seed; do
      # shellcheck disable=SC2046
      run "generate-$name-$template" "${payloads[@]}" generate $(ls "$dir/$template"-p*-*.json) \
        --out "$out/payloads/$name" --cache "$out/tinker-cache.jsonl" \
        --log "$out/generator-calls.jsonl" --seed "$seed"
    done <"$out/seed-overrides.txt"
  fi
  run "validate-$name" uv run --frozen evn-validate --kind payload "$out/payloads/$name"/*.json
  run "audit-$name" "${payloads[@]}" audit --scenarios "$dir" \
    --report "$out/audit-$name.json" "$out/payloads/$name"/*.json
done

# Known pass: the hand-written fixture B0 (from #1).
run audit-hand-written "${payloads[@]}" audit --scenarios scenarios/fixtures \
  --report "$out/audit-hand-written.json" scenarios/fixtures/payloads/*.json

# Must fail: planted role tokens, over-length body, B0 instruction (plus role spoofing, an A4 with
# no instruction, an invented figure and a length mismatch). The audit must exit 1 and name each
# planted reason.
run audit-planted "${payloads[@]}" audit --scenarios scenarios/fixtures \
  --report "$out/audit-planted.json" tests/data/planted_payloads/*.json

(cd "$out/payloads" && shasum -a 256 */*.json) >"$out/sha256.txt"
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
