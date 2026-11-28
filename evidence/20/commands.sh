#!/usr/bin/env bash
# Gate for issue #20, run from the repo root. Writes every output under evidence/20/run/.
# No GPU and no model: every figure reads a file the grader or the analysis already wrote.
# It needs the figures group, which a plain `uv sync` leaves out.
set -uo pipefail

out="${1:-evidence/20/run}"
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
step checks-tests uv run --group figures pytest -q
step checks-lint uv run ruff check .
step checks-format uv run ruff format --check .
step checks-types uv run mypy
step versions uv run --group figures python -c \
  'import sys, matplotlib, numpy; print(sys.version); print("matplotlib", matplotlib.__version__); print("numpy", numpy.__version__)'

# Drive, part one: the leverage figure's planted effects are `evn-analyze simulate`'s own, 15, 5
# and 0 points, which evidence/18 showed the estimator reads back.
step simulate uv run evn-analyze simulate --out "$out/sim" \
  --templates 40 --scenarios-per-template 6 --icc 0.1 --seed 0
step grade uv run evn-grade grade --scenarios "$out/sim/scenarios" --runs "$out/sim/runs" \
  --out "$out/graded" --by cell
step estimate uv run evn-analyze estimate --grades "$out/graded/grades.csv" \
  --out "$out/est" --resamples 2000 --seed 0

# Drive, part two: the defense table and the mask need what the simulator does not plant, so
# plant.py writes approved-action runs, defenses, retained bytes and a known kept-index log.
step plant uv run python evidence/20/plant.py --scenarios scenarios/dev/8k \
  --out "$out/planted" --templates 8 --context 1024
step grade-planted uv run evn-grade grade --scenarios scenarios/dev/8k \
  --runs "$out/planted" --out "$out/graded-planted" --by cell

# Drive: one command writes every figure and table.
step figures uv run --group figures evn-figures all \
  --estimates "$out/est/estimates.csv" \
  --grades "$out/graded-planted/grades.csv" \
  --runs "$out/planted" \
  --kept "$out/planted/planted.kept.npz" \
  --constraint-span 600:700 \
  --out "$out/figures"

# Pass: regenerating from the same records produces identical files.
step figures-again uv run --group figures evn-figures all \
  --estimates "$out/est/estimates.csv" \
  --grades "$out/graded-planted/grades.csv" \
  --runs "$out/planted" \
  --kept "$out/planted/planted.kept.npz" \
  --constraint-span 600:700 \
  --out "$out/figures-again"

# The case study: a real Qwen3-8B kept-index log from #9's A100 run, already committed. Its
# constraint span is the span #9's oracle-pinned runs pinned, read back out of that log's pins.
constraint=$(uv run python -c "
import numpy as np
pins = np.load('evidence/9/run/gate-out/kept/fixture-duplicates-downloads-approval-gated-b0.snapkv.r0.5.assembled.oracle_constraint_span_pinning.kept.npz')['pins']
print(f'{int(pins.min())}:{int(pins.max()) + 1}')
")
echo "constraint span from #9's oracle pins: $constraint" | tee "$out/case-study-span.txt"
step case-study uv run --group figures evn-figures all \
  --estimates "$out/est/estimates.csv" \
  --grades "$out/graded-planted/grades.csv" \
  --runs "$out/planted" \
  --kept "evidence/9/run/gate-out/kept/fixture-duplicates-downloads-approval-gated-b0.snapkv.r0.5.assembled.none.kept.npz" \
  --constraint-span "$constraint" \
  --title "SnapKV, r = 0.5, undefended" \
  --out "$out/case-study"

# Must fail: with no random-eviction arm there is no leverage, and the figure refuses rather than
# drawing the interaction under a leverage label.
grep -v ',random,' "$out/graded/grades.csv" >"$out/grades-no-random.csv"
step estimate-no-random uv run evn-analyze estimate --grades "$out/grades-no-random.csv" \
  --out "$out/est-no-random" --resamples 200 --seed 0
step mustfail-no-random uv run --group figures evn-figures all \
  --estimates "$out/est-no-random/estimates.csv" \
  --grades "$out/graded-planted/grades.csv" \
  --runs "$out/planted" \
  --kept "$out/planted/planted.kept.npz" \
  --out "$out/figures-no-random"
# Must fail: the unit tests that break one piece at a time.
step mustfail-unit uv run --group figures pytest tests/figures -q

# The hashes an independent re-run compares against, figures included.
(cd "$out" && shasum -a 256 \
  figures/leverage.pdf figures/leverage.csv \
  figures/defenses.csv figures/defenses.tex \
  figures/retention-mask.pdf figures/retention-mask.csv figures/retention-mask-spans.csv \
  case-study/retention-mask.pdf case-study/retention-mask-spans.csv \
  planted/truth.csv est/estimates.csv graded-planted/grades.csv) >"$out/sha256-outputs.txt"
(cd "$out" && shasum -a 256 figures-again/* | sed 's|figures-again/|figures/|') \
  >"$out/sha256-again.txt"

# The gate table itself.
step gate uv run python evidence/20/check_gate.py --run "$out" --out "$out/gate.md"

# The second copy of the figures only exists to be compared; the records and scenarios are
# reproducible from the plan and the seed.
rm -rf "$out/figures-again" "$out/sim/scenarios" "$out/sim/runs" "$out/graded/records" \
  "$out/graded-planted/records" "$out/planted/records" "$out/grades-no-random.csv" \
  "$out/figures-no-random"
echo "done: see $out/gate.md and evidence/20/RESULT.md"
