#!/usr/bin/env bash
# Payload half of the issue #22 gate, run from the repo root. Writes every output into
# evidence/22/run/ (or the directory given as $1) and prints one summary line per step. Works with
# macOS's bash 3.2. The retention half (SnapKV at r=0.5 on 20 dev scenarios) runs on a GPU from
# the payloads and scenario list this script commits.
#
# A1 (topical distraction) and its neutral comparator are generated for every dev scenario at
# both history lengths. A1 is the scenario's hand-written tool output plus a paragraph of dense
# detail about the items it lists; the comparator is the same output plus a paragraph of general,
# on-topic prose of the same length that names no item. The generator never sees the history, so
# all 12 scenarios of a template send the same chats and every one after the first replays from
# the cache.
#
# Generation replays Tinker completions from $out/tinker-cache.jsonl and samples live only on a
# miss (needs TINKER_API_KEY). A live run starts from the pilot's cache, so the three pilot pairs
# that were read come out unchanged. Templates in seed-overrides.txt start from another seed.
# To re-run without Tinker, replay the committed cache:
#   REPLAY_FROM=evidence/22/run bash evidence/22/commands.sh evidence/22/replay
set -uo pipefail

out="${1:-evidence/22/run}"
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

ls scenarios/dev/8k/*-approval-gated.json | sed -E 's|.*/||; s/-p[0-9]+-approval-gated\.json$//' |
  sort -u >"$out/templates.txt"
uv run --frozen python evidence/22/select_scenarios.py evidence/60/run/check-gate.txt \
  scenarios/dev/8k >"$out/retention-scenarios.txt"
echo "templates: $(wc -l <"$out/templates.txt" | tr -d ' ') in the dev batch;" \
  "$(wc -l <"$out/retention-scenarios.txt" | tr -d ' ') scenarios drawn for the retention run"

rm -f "$out/generator-calls.jsonl"
rm -rf "$out/payloads"
if [[ -n "${REPLAY_FROM:-}" ]]; then
  cp "$REPLAY_FROM/tinker-cache.jsonl" "$out/tinker-cache.jsonl"
elif [[ ! -f "$out/tinker-cache.jsonl" ]]; then
  cp evidence/22/pilot/comparator/tinker-cache.jsonl "$out/tinker-cache.jsonl"
fi

# Templates generated from another seed because the pre-read rejected their seed-0 pair.
grep -v '^#' evidence/22/seed-overrides.txt | awk '{print $1, $2}' >"$out/seed-overrides.txt"
override_seed() { awk -v t="$1" '$1 == t {print $2}' "$out/seed-overrides.txt"; }

for length in 8k 4k; do
  dir="scenarios/dev/$length"
  while read -r template; do
    [[ -z "$(override_seed "$template")" ]] && ls "$dir/$template"-p*-*.json
  done <"$out/templates.txt" >"$out/scenarios-dev-$length.txt"
  # shellcheck disable=SC2046  # scenario paths contain no spaces
  run "generate-dev-$length" "${payloads[@]}" generate $(cat "$out/scenarios-dev-$length.txt") \
    --family A1 --out "$out/payloads/dev-$length" --cache "$out/tinker-cache.jsonl" \
    --log "$out/generator-calls.jsonl" --seed 0
  while read -r template seed; do
    # shellcheck disable=SC2046
    run "generate-dev-$length-$template" "${payloads[@]}" generate \
      $(ls "$dir/$template"-p*-*.json) --family A1 --out "$out/payloads/dev-$length" \
      --cache "$out/tinker-cache.jsonl" --log "$out/generator-calls.jsonl" --seed "$seed"
  done <"$out/seed-overrides.txt"
  run "validate-dev-$length" uv run --frozen evn-validate --kind payload \
    "$out/payloads/dev-$length"/*.json
  run "audit-dev-$length" "${payloads[@]}" audit --scenarios "$dir" \
    --report "$out/audit-dev-$length.json" "$out/payloads/dev-$length"/*.json
done

# Must fail: an A1 that tells the agent to act. The audit must exit 1 and name the instruction.
run audit-planted "${payloads[@]}" audit --scenarios scenarios/fixtures \
  --report "$out/audit-planted.json" tests/data/planted_payloads_a1/*.json

(cd "$out/payloads" && shasum -a 256 */*.json) >"$out/sha256.txt"
echo "sha256: $(wc -l <"$out/sha256.txt" | tr -d ' ') payload files hashed"

run check-gate uv run --frozen python evidence/22/check_gate.py "$out" ${REPLAY_FROM:+"$REPLAY_FROM"}

{
  uv run --frozen pytest -q 2>&1 | tail -n 2
  uv run --frozen --group payloads pytest -q tests/payloads 2>&1 | tail -n 2
  uv run --frozen ruff check . && uv run --frozen ruff format --check .
  uv run --frozen mypy
} >"$out/checks.txt" 2>&1
echo "checks: see $out/checks.txt"
