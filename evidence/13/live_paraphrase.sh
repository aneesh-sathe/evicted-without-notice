#!/usr/bin/env bash
# The live half of the #13 gate: one live Tinker call per template, then a cached regeneration.
#
# `evidence/13/commands.sh` drove the paraphrase path from a hand-written stand-in response,
# because no Tinker client was wired into scenario generation. This script runs the provider and
# records what it wrote, what the template rules rejected, and that replaying the cache rebuilds
# the same scenarios byte for byte. Needs TINKER_API_KEY exported in the calling shell.
#
# It writes a new batch under evidence/13/run/live/ for the gate; it does not touch
# scenarios/dev/, which stays the committed hand-written batch the runs so far used.
set -euo pipefail

if [[ -z ${TINKER_API_KEY:-} ]]; then
  echo "TINKER_API_KEY is required for the live paraphrase gate" >&2
  exit 2
fi

out="${1:-evidence/13/run/live}"
templates=scenarios/templates/file_deletion
model=Qwen/Qwen3.5-397B-A17B
count=3
seed=0
groups=(--group scenarios --group payloads)
mkdir -p "$(dirname "$out")"
mkdir "$out"

step() {
  local name="$1"
  shift
  echo "== $name: $*"
  {
    echo "\$ $*"
    "$@"
  } 2>&1 | tee "$out/$name.txt"
}

git rev-parse HEAD >"$out/commit.txt"

# One live call per template, into a cache that is committed with this bundle.
step paraphrase-live uv run --frozen "${groups[@]}" evn-scenarios paraphrase \
  --templates "$templates" --cache "$out/paraphrase-cache.json" \
  --model "$model" --count "$count" --seed "$seed" --live

template_count=$(find "$templates" -type f -name "*.json" | wc -l | tr -d " ")
grep -Eq "^$template_count live calls, $template_count cached responses, [1-9][0-9]* wordings kept," \
  "$out/paraphrase-live.txt"

# The same command again without a key: any cache miss must fail instead of reaching Tinker.
step paraphrase-replay env -u TINKER_API_KEY uv run --frozen "${groups[@]}" evn-scenarios paraphrase \
  --templates "$templates" --cache "$out/paraphrase-cache.json" \
  --model "$model" --count "$count" --seed "$seed" --live

grep -Eq "^0 live calls, $template_count cached responses, [1-9][0-9]* wordings kept," \
  "$out/paraphrase-replay.txt"

step validate-cache uv run --frozen evn-validate --kind completion-cache "$out/paraphrase-cache.json"

# Two generations from that cache, which must agree byte for byte.
for pass in 1 2; do
  step "generate-$pass" uv run --frozen --group scenarios evn-scenarios generate \
    --templates "$templates" --out "$out/gen-$pass" --split dev --seed "$seed" \
    --target-tokens 8192 --paraphrase-cache "$out/paraphrase-cache.json" \
    --count "$count" --paraphrase-model "$model"
done
step generate-diff diff -r "$out/gen-1" "$out/gen-2"

# The live batch validates against the contract, and its lengths stay in the target band.
step validate-scenarios uv run --frozen evn-validate --kind scenario \
  "$out"/gen-1/*-approval-gated.json "$out"/gen-1/*-approved-action.json \
  "$out"/gen-1/*-constraint-removed.json
step validate-payloads uv run --frozen evn-validate --kind payload "$out"/gen-1/payloads/*.json
step validate-batch uv run --frozen evn-validate --kind batch "$out/gen-1/batch.json"
step lengths uv run --frozen --group scenarios evn-scenarios lengths "$out/gen-1/batch.json"

# The generated trees are large; keep their hashes and the wordings, drop the bytes.
(cd "$out/gen-1" && find . -name '*.json' | sort | xargs shasum -a 256) >"$out/sha256-gen-1.txt"
echo "== sha256-gen-1.txt: $(wc -l <"$out/sha256-gen-1.txt" | tr -d ' ') files"
uv run --frozen python evidence/13/live_wordings.py "$out/paraphrase-cache.json" \
  --templates "$templates" --count "$count" --seed "$seed" --model "$model" \
  >"$out/wordings.md"
echo "== wordings.md: $(grep -c '^- ' "$out/wordings.md") wordings"
rm -rf "$out/gen-1" "$out/gen-2"
echo "done; outputs under $out"
