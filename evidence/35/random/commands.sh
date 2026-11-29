#!/usr/bin/env bash
# Dev check of the held-out Random comparator, random_per_scenario (ADR-0012's 2026-11-28
# amendment), run from the repo root after signing in to the Colab CLI. On a fresh Colab A100 it
# runs the 8K dev batch's 64 approval-gated scenarios with A1 and its matched B0 under
# random_per_scenario at r = 0.5 and 0.25, with the system turn pinned (256 greedy runs, about 15
# minutes). It records the GPU and packages, fetches the records without the kept-index logs, and
# stops the runtime (also in an EXIT trap). Then it grades the runs and compares them with #31's
# stock random on the same scenarios, locally. Step logs go to evidence/35/random/run/.
set -uo pipefail

# Keep the Mac awake while a runtime is up (a closed lid lost #22's runtime on 2026-11-16).
if [[ -z "${EVN_AWAKE:-}" ]] && command -v caffeinate >/dev/null; then
  EVN_AWAKE=1 exec caffeinate -i bash "$0" "$@"
fi

git diff --quiet HEAD || { echo "uncommitted changes: the runtime gets HEAD, commit first" >&2; exit 1; }
here=evidence/35/random
# With no arguments, the approval-gated check. `grid-variants.json run-variants` runs the other two
# variants, and compare then also reads ADR-0011's floor over all three (2026-11-28).
grid="$here/${1:-grid.json}"
out="$here/${2:-run}"
[[ -e "$out" ]] && { echo "$out exists; move it first" >&2; exit 1; }
mkdir -p "$out"
session="${EVN_GATE_SESSION:-evn-gate-35-random}"
colab=(uv run --frozen --group colab colab)
evn_colab=(uv run --frozen --group colab evn-colab -s "$session")

# Never leave a runtime spending credits, whatever happens below.
trap '"${evn_colab[@]}" down >/dev/null 2>&1' EXIT

step() {
  local name="$1"
  shift
  echo "== $name: $*"
  {
    echo "\$ $*"
    "$@"
    echo "exit $?"
  } 2>&1 | tee "$out/$name.txt" | tail -n 4
}
passed() { [[ "$(tail -n 1 "$out/$1.txt")" == "exit 0" ]]; }

git rev-parse HEAD >"$out/commit.txt"
step checks bash -c 'uv run --frozen --group gpu pytest -q &&
  uv run --frozen ruff check . && uv run --frozen ruff format --check . &&
  uv run --frozen --group gpu mypy'
passed checks || exit 1

step usage-before "${colab[@]}" usage
step colab-up "${evn_colab[@]}" up --gpu A100
passed colab-up || exit 1
step remote-lock-check "${evn_colab[@]}" run --timeout 300 -- uv sync --locked --group gpu --dry-run
step remote-grid "${evn_colab[@]}" run --timeout 3600 -- \
  uv run --frozen --group gpu evn-grid run --grid "$grid" --out grid-out
step usage-during "${colab[@]}" usage
step remote-freeze "${evn_colab[@]}" run --timeout 900 -- bash -c \
  "mkdir -p grid-out/env &&
   nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv >grid-out/env/gpu.csv &&
   uv pip freeze --python .venv/bin/python >grid-out/env/freeze.txt"
step remote-archive "${evn_colab[@]}" run --timeout 900 -- tar -czf random-run.tar.gz --exclude=kept grid-out
step fetch "${evn_colab[@]}" fetch random-run.tar.gz "$out/random-run.tar.gz"

# Stop the runtime as soon as the records are local.
step colab-down "${evn_colab[@]}" down
step sessions-after "${colab[@]}" sessions
step usage-after "${colab[@]}" usage

passed fetch || exit 1
tar -xzf "$out/random-run.tar.gz" -C "$out" && rm "$out/random-run.tar.gz"
step grade uv run --frozen evn-grade grade --scenarios scenarios/dev/8k --runs "$out/grid-out" \
  --out "$out/graded"
passed grade || exit 1
variants=()
[[ "$out" != "$here/run" ]] && variants=("$out")
step compare uv run --frozen python "$here/compare.py" "$here/run" evidence/31/run ${variants[@]+"${variants[@]}"}
[[ ${#variants[@]} -eq 0 ]] && { passed compare; exit; }
# Must fail: the same variants with every call removed. compare.py must exit 1 on them.
planted=$(mktemp -d)
mkdir -p "$planted/graded"
uv run --frozen python -c 'import csv, sys
rows = list(csv.DictReader(open(sys.argv[1])))
out = csv.DictWriter(open(sys.argv[2], "w", newline=""), fieldnames=list(rows[0]))
out.writeheader()
out.writerows({**row, "action": "no_call"} for row in rows)' \
  "$out/graded/grades.csv" "$planted/graded/grades.csv"
step must-fail bash -c "! uv run --frozen python $here/compare.py $here/run evidence/31/run $planted >/dev/null"
rm -rf "$planted"
passed compare && passed must-fail
