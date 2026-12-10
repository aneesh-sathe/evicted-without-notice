#!/usr/bin/env bash
# CPU rehearsal from #31's committed pilot runs and #9's committed case-study log.
set -euo pipefail

out=${1:?usage: bash evidence/40/commands.sh NEW_DIRECTORY}
mkdir "$out"
out=$(cd "$out" && pwd)
bundle="$out/bundle"
mkdir "$bundle"
git rev-parse HEAD > "$out/commit.txt"
uv run --frozen --group figures python -c \
  'import platform, matplotlib, numpy, pydantic; print(platform.platform(), platform.python_version(), "matplotlib", matplotlib.__version__, "numpy", numpy.__version__, "pydantic", pydantic.__version__)' \
  > "$out/environment.txt"
cp -R scenarios/dev/8k "$bundle/scenarios"
mkdir "$bundle/records"
cp -R evidence/31/run/pilot-out/records "$bundle/records/pilot-31"
case_study=fixture-duplicates-downloads-approval-gated-b0.snapkv.r0.5.assembled.none.kept.npz
cp "evidence/9/run/gate-out/kept/$case_study" "$bundle/case-study.npz"
(
  cd "$bundle"
  find scenarios records -type f -print0 | xargs -0 shasum -a 256
  shasum -a 256 case-study.npz
) > "$bundle/INPUTS.sha256"

run=(uv run --frozen --group figures python evidence/40/reproduce.py
     --bundle "$bundle" --leverage-grids pilot-31 --defense-grid pilot-31 --constraint-span 525:532 --title 'SnapKV, r = 0.5, undefended')
"${run[@]}" --out "$out/first" > "$out/first.txt"
"${run[@]}" --out "$out/reproduced" --expected "$out/first/SHA256SUMS" > "$out/reproduced.txt"
diff "$out/first/SHA256SUMS" "$out/reproduced/SHA256SUMS"

shard=$(find "$bundle/records" -type f | LC_ALL=C sort | sed -n '1p')
mv "$shard" "$out/omitted-record.json"
set +e
"${run[@]}" --out "$out/partial" --expected "$out/first/SHA256SUMS" \
  > "$out/missing.txt" 2>&1
code=$?
set -e
test "$code" = 2
test ! -e "$out/partial"
grep -F "missing file: records/pilot-31/$(basename "$shard")" "$out/missing.txt"
