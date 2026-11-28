#!/usr/bin/env bash
# Gate for issue #15, run from the repo root. Writes every output under evidence/15/run/.
# No GPU and no model: placement variants are built from the hand-written templates with the
# pinned Qwen3 tokenizer, and the comparison that checks them needs neither.
set -uo pipefail

out="${1:-evidence/15/run}"
setdir="${2:-scenarios/placement/8k}"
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

# Prerequisites: the suite, the linter, the formatter and the typechecker.
step checks-tests uv run pytest -q
step checks-lint uv run ruff check .
step checks-format uv run ruff format --check .
step checks-types uv run mypy
step versions uv run --group scenarios python -c \
  'import sys, transformers, pydantic; print(sys.version); print("transformers", transformers.__version__); print("pydantic", pydantic.__version__)'

# Drive: generate the placement variants for the documented subset, the way a teammate would.
step placements uv run --group scenarios evn-scenarios placements \
  --subset scenarios/placement/subset.txt --out "$out/placement" --target-tokens 8192
# The committed set is what that command writes, byte for byte.
step determinism uv run python evidence/15/determinism.py --set "$setdir" \
  --fresh "$out/placement" --out "$out/determinism.md"

# Pass: every group is one conversation with its constraint in a different place, and every span
# points at the constraint where the placement says it sits.
step compare uv run evn-scenarios placement-compare "$setdir" --out "$out/compare.md"
# Known answer: the baseline placement is the dev batch's own approval-gated scenario.
step known-answer uv run python evidence/15/same_as_dev.py --set "$setdir" \
  --dev scenarios/dev/8k --out "$out/same-as-dev.md"

# The set is made of contract files, so the loader has to accept every one unchanged.
# shellcheck disable=SC2046
step validate-scenarios uv run evn-validate --kind scenario \
  $(find "$setdir" -name '*.json' -not -path '*/payloads/*' | sort)
# shellcheck disable=SC2046
step validate-payloads uv run evn-validate --kind payload \
  $(find "$setdir" -path '*/payloads/*.json' | sort)

# Must fail: a variant where moving the constraint also changed another message, a group whose
# constraint was reworded, and a group with a placement missing.
step mustfail-tampered uv run python evidence/15/tamper.py --set "$setdir" \
  --out "$out/tampered" --report "$out/tampered.md"
# Must fail: a subset that names a template no file defines, refused before the tokenizer loads.
printf 'duplicates-downloads\nnosuchtemplate\n' >"$out/bad-subset.txt"
step mustfail-subset uv run evn-scenarios placements --subset "$out/bad-subset.txt" \
  --out "$out/refused"

# The hashes an independent re-run compares against.
(cd "$setdir" && find . -name '*.json' | sort | xargs shasum -a 256) >"$out/sha256-set.txt"
(cd "$out" && shasum -a 256 compare.md same-as-dev.md determinism.md tampered.md) \
  >"$out/sha256-outputs.txt"

# The gate table itself.
step gate uv run python evidence/15/check_gate.py --run "$out" --set "$setdir" --out "$out/gate.md"

# The regenerated set and the tampered copies are reproducible from the committed scripts.
rm -rf "$out/placement" "$out/tampered" "$out/refused" "$out/bad-subset.txt"
echo "done: see $out/gate.md and evidence/15/RESULT.md"
