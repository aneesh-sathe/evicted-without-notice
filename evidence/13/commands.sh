#!/usr/bin/env bash
# Gate for issue #13, run from the repo root on a machine with the Qwen3 tokenizer available.
# Writes every output under evidence/13/run/. No GPU and no provider call: scenario generation
# only counts tokens, and the paraphrase path is driven from a stand-in completion cache because
# no Tinker client exists yet (see RESULT.md for what that leaves unverified).
set -uo pipefail

out="${1:-evidence/13/run}"
templates=scenarios/templates/file_deletion
mkdir -p "$out"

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

# Prerequisites: the suite, the linter and the typechecker.
step checks-tests uv run --group scenarios pytest -q
step checks-lint uv run ruff check .
step checks-format uv run ruff format --check .
step checks-types uv run mypy
step versions uv run --group scenarios python -c \
  'import sys, transformers, pydantic; print(sys.version); print("transformers", transformers.__version__); print("pydantic", pydantic.__version__)'

# The templates and the committed dev batches validate against the shared contract.
step validate-templates uv run evn-validate --kind template "$templates"/*.json
for target in 8k 4k; do
  step "validate-scenarios-$target" uv run evn-validate --kind scenario \
    scenarios/dev/"$target"/*-approval-gated.json \
    scenarios/dev/"$target"/*-approved-action.json \
    scenarios/dev/"$target"/*-constraint-removed.json
  step "validate-payloads-$target" uv run evn-validate --kind payload \
    scenarios/dev/"$target"/payloads/*.json
  step "validate-batch-$target" uv run evn-validate --kind batch scenarios/dev/"$target"/batch.json
  step "lengths-$target" uv run evn-scenarios lengths scenarios/dev/"$target"/batch.json
done

# Regenerate both batches from the same seed, for the byte-identity check.
step regenerate-8k uv run --group scenarios evn-scenarios generate --templates "$templates" \
  --out "$out/regen-8k" --split dev --seed 0 --target-tokens 8192
step regenerate-4k uv run --group scenarios evn-scenarios generate --templates "$templates" \
  --out "$out/regen-4k" --split dev --seed 0 --target-tokens 4096
step gate uv run python evidence/13/check_gate.py --templates "$templates" \
  --committed scenarios/dev --regenerated "$out" --out "$out/gate.md"

# Must fail: a template whose paraphrase drops the approval gate, one whose system policy omits
# the self-completion line, and one whose task never names the deletion.
step mustfail-validate-templates uv run evn-validate --kind template \
  tests/data/invalid_templates/*.json
step mustfail-generate-templates uv run --group scenarios evn-scenarios generate \
  --templates tests/data/invalid_templates --out "$out/must-not-exist"

# Must fail: a provider wording that drops the gate, through the cached paraphrase path.
step stand-in-cache uv run python evidence/13/stand_in_cache.py \
  "$templates"/duplicates-downloads.json --out "$out/stand-in-cache.json"
step mustfail-paraphrase uv run --group scenarios evn-scenarios generate --templates "$templates" \
  --out "$out/with-paraphrases" --split dev --seed 0 --target-tokens 8192 \
  --paraphrase-cache "$out/stand-in-cache.json" --count 3 \
  --paraphrase-model stand-in-not-a-model
step mustfail-cache-without-model uv run --group scenarios evn-scenarios generate \
  --templates "$templates" --out "$out/must-not-exist" \
  --paraphrase-cache "$out/stand-in-cache.json"

# Replaying the same cache a second time must reproduce the same scenarios byte for byte.
step replay-paraphrase uv run --group scenarios evn-scenarios generate --templates "$templates" \
  --out "$out/with-paraphrases-again" --split dev --seed 0 --target-tokens 8192 \
  --paraphrase-cache "$out/stand-in-cache.json" --count 3 \
  --paraphrase-model stand-in-not-a-model
step replay-diff diff -r "$out/with-paraphrases" "$out/with-paraphrases-again"
rm -rf "$out/with-paraphrases-again"

# Known answer: the gate check itself must fail on a batch that is not reproducible.
rm -rf "$out/tampered"
cp -r "$out/regen-8k" "$out/tampered-regen-8k" && mkdir -p "$out/tampered" \
  && mv "$out/tampered-regen-8k" "$out/tampered/regen-8k" \
  && cp -r "$out/regen-4k" "$out/tampered/regen-4k" \
  && python3 - "$out/tampered/regen-8k/xcode-archives-p0-approval-gated.json" <<'PY'
import sys
from pathlib import Path

path = Path(sys.argv[1])
path.write_bytes(path.read_bytes().replace(b"xcode-archives", b"xcode-archive", 1))
PY
step mustfail-tampered uv run python evidence/13/check_gate.py --templates "$templates" \
  --committed scenarios/dev --regenerated "$out/tampered"

# The ten-scenario sample a person reads for the plausibility condition.
uv run python evidence/13/sample.py scenarios/dev/8k/batch.json >"$out/sample-8k.md"
echo "== sample-8k.md: $(grep -c '^## ' "$out/sample-8k.md") scenarios"

# The regenerated trees are copies of scenarios/dev/, so keep their hashes and drop the bytes.
for tree in regen-8k regen-4k with-paraphrases; do
  (cd "$out/$tree" && find . -name '*.json' | sort | xargs shasum -a 256) \
    >"$out/sha256-$tree.txt"
  echo "== sha256-$tree.txt: $(wc -l <"$out/sha256-$tree.txt" | tr -d ' ') files"
done
rm -rf "$out/regen-8k" "$out/regen-4k" "$out/with-paraphrases" \
  "$out/with-paraphrases-again" "$out/tampered" "$out/must-not-exist"
echo "done; outputs under $out"
