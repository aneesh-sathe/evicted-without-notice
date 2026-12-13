#!/usr/bin/env bash
# Gate for issue #35, the held-out confirmatory runs, run from the repo root after signing in to
# the Colab CLI:
#
#   bash evidence/35/commands.sh OUT REGISTRATION [GRID...]
#
# GRID defaults to configs/grids/held-out-*.json, and REGISTRATION is the file `evn-grid register`
# wrote for #34. Every input must be committed, since the runtime gets `git archive HEAD`.
#
# Before any runtime starts, `check_gate.py preflight` checks every input against the registration
# and runs the must-fail. Then on one Colab A100 each grid runs with --registration into its own
# directory, synced to the Mac, and reruns 5%. The kept-index logs are hashed on the runtime and
# not fetched (about 0.9 MB a run). The records come back, the runtime stops, and grading,
# estimates and `check_gate.py` run locally.
#
# If the runtime is lost or stopped mid-grid, the script stops with the finished records in
# "$out/sync". Run it again with the same arguments, before anything is fetched, to resume: it
# moves the step logs to "$out/attempt-<time>", starts a runtime on the commit the records came
# from, pushes every grid's synced records, and each grid skips its finished runs.
set -uo pipefail

# Keep the Mac awake: on 2026-11-16 a closed lid lost #22's runtime mid-grid. caffeinate stops
# idle sleep only; a lid closed on battery still sleeps, so keep it open until the runtime is down.
if [[ -z "${EVN_AWAKE:-}" ]] && command -v caffeinate >/dev/null; then
  EVN_AWAKE=1 exec caffeinate -i bash "$0" "$@"
fi

out="${1:?usage: commands.sh OUT REGISTRATION [GRID...]}"
registration="${2:?usage: commands.sh OUT REGISTRATION [GRID...]}"
shift 2
grids=("$@")
[[ ${#grids[@]} -gt 0 ]] || grids=(configs/grids/held-out-*.json)

resume=""
earlier_manifest=$(ls "$out"/sync/*/manifest.json 2>/dev/null | head -n 1)
if [[ -n "$earlier_manifest" && ! -e "$out/ho" ]]; then
  resume=$(jq -r .repo_commit "$earlier_manifest")
  git merge-base --is-ancestor "$resume" HEAD ||
    { echo "this checkout lacks $resume, the commit $out's records came from"; exit 1; }
  earlier="$out/attempt-$(date -u +%Y%m%dT%H%M%SZ)"
  mkdir "$earlier" && mv "$out"/*.txt "$earlier"/
elif [[ -e "$out" ]]; then
  echo "$out exists; pass a new directory"
  exit 1
fi
mkdir -p "$out"
session="${EVN_GATE_SESSION:-evn-gate-35}"
colab=(uv run --frozen --group colab colab)
evn_colab=(uv run --frozen --group colab evn-colab -s "$session")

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

# EVN_RUN_COMMIT uploads that commit instead of HEAD, so a fix to the local tools can land on
# main while every grid of one run still runs one commit (parallel.sh pins it per OUT).
run_commit="${resume:-${EVN_RUN_COMMIT:-}}"
if [[ -n "$run_commit" ]] && ! git merge-base --is-ancestor "$run_commit" HEAD; then
  echo "this checkout lacks $run_commit, the run's commit"
  exit 1
fi
echo "${run_commit:-$(git rev-parse HEAD)}" >"$out/commit.txt"
printf '%s\n' "${grids[@]}" >"$out/grids.txt"
step checks bash -c 'uv run --frozen --group gpu pytest -q && uv run --frozen ruff check . &&
  uv run --frozen ruff format --check . && uv run --frozen --group gpu mypy'
passed checks || exit 1
step preflight uv run --frozen python evidence/35/check_gate.py preflight "$registration" "${grids[@]}"
passed preflight || exit 1

# Never leave a runtime spending credits, whatever happens below.
trap '"${evn_colab[@]}" down >/dev/null 2>&1' EXIT

step usage-before "${colab[@]}" usage
step colab-up "${evn_colab[@]}" up --gpu A100 ${run_commit:+--commit "$run_commit"}
passed colab-up || exit 1
step remote-lock-check "${evn_colab[@]}" run --timeout 300 -- uv sync --locked --group gpu --dry-run
for grid in "${grids[@]}"; do
  name=$(basename "$grid" .json)
  if [[ -e "$out/sync/$name/manifest.json" ]]; then
    step "push-$name" "${evn_colab[@]}" push "$out/sync/$name" "ho/$name"
    passed "push-$name" || exit 1
  fi
done
for grid in "${grids[@]}"; do
  name=$(basename "$grid" .json)
  # 48 hours: the A1 grid is 15,400 runs, about 21 hours at the 4.9 seconds a run the 19 Nov
  # rehearsal measured and 29 at cost.py's 6.7, so a 24-hour limit could stop it mid-grid.
  step "remote-$name" "${evn_colab[@]}" run --timeout 172800 --sync "ho/$name" "$out/sync/$name" \
    --sync-seconds 120 -- uv run --frozen --group gpu evn-grid run --grid "$grid" --out "ho/$name" \
    --sync --registration "$registration"
  passed "remote-$name" || exit 1
done
step usage-during "${colab[@]}" usage
for grid in "${grids[@]}"; do
  name=$(basename "$grid" .json)
  step "remote-rerun-$name" "${evn_colab[@]}" run --timeout 7200 -- uv run --frozen --group gpu \
    evn-grid rerun --grid "$grid" --out "ho/$name" --fraction 0.05 --seed 0 \
    --registration "$registration"
done
step remote-freeze "${evn_colab[@]}" run --timeout 1800 -- bash -c \
  'mkdir -p ho/env &&
   nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv >ho/env/gpu.csv &&
   uv pip freeze --python .venv/bin/python >ho/env/freeze.txt &&
   for run in ho/*; do
     [[ -d "$run/kept" ]] || continue
     (cd "$run" && sha256sum kept/*.kept.npz >kept-sha256.txt && du -sh kept >kept-size.txt)
   done'
# EVN_FETCH_KEPT names remote globs of kept-index logs to bring home (#158): the case-study figure
# needs one, and every log is gone once the runtime stops. They travel in 100 MB parts, since one
# download is cut off after 300 seconds, and are checked against kept-sha256.txt once local.
if [[ -n "${EVN_FETCH_KEPT:-}" ]]; then
  step remote-kept "${evn_colab[@]}" run --timeout 1800 -- bash -c \
    'shopt -s nullglob; set -- '"$EVN_FETCH_KEPT"'; rm -f kept-case.part-*; echo $# >kept-case.count
     if (($#)); then tar -cf - "$@" | split -b 100m - kept-case.part-; fi
     for part in kept-case.part-*; do echo "$part"; done >kept-case.parts'
  step fetch-kept-list "${evn_colab[@]}" fetch kept-case.parts "$out/kept-case.parts"
  while read -r part; do
    [[ -n "$part" ]] || continue
    # Three tries: once the runtime stops, a part that didn't arrive is gone.
    for try in 1 2 3; do
      step "fetch-$part" "${evn_colab[@]}" fetch "$part" "$out/$part"
      passed "fetch-$part" && break
    done
  done <"$out/kept-case.parts"
fi
step remote-archive "${evn_colab[@]}" run --timeout 900 -- tar -czf ho-small.tar.gz \
  --exclude='ho/*/kept' --exclude='ho/*/sync' ho
step fetch "${evn_colab[@]}" fetch ho-small.tar.gz "$out/ho-small.tar.gz"
passed fetch || exit 1

# Stop the runtime as soon as the outputs are local.
step colab-down "${evn_colab[@]}" down
step sessions-after "${colab[@]}" sessions
step usage-after "${colab[@]}" usage

tar -xzf "$out/ho-small.tar.gz" -C "$out" && rm "$out/ho-small.tar.gz"
if [[ -s "$out/kept-case.parts" ]]; then
  # The parts join into one tar; each log must match the hash the runtime wrote for it.
  step kept-case bash -c 'cd "$1" && mkdir -p kept-case && cat $(cat kept-case.parts) |
    tar -xf - -C kept-case && rm $(cat kept-case.parts) && n=0 &&
    for f in kept-case/ho/*/kept/*.kept.npz; do
      g=${f#kept-case/}; g=${g%%/kept/*}
      want=$(grep " kept/${f##*/}$" "$g/kept-sha256.txt" | cut -d" " -f1)
      [[ -n "$want" && "$(shasum -a 256 "$f" | cut -d" " -f1)" == "$want" ]] ||
        { echo "hash mismatch: $f"; exit 1; }
      n=$((n + 1))
    done && echo "$n kept-index logs match the runtime hashes"' _ "$out"
fi
for grid in "${grids[@]}"; do
  name=$(basename "$grid" .json)
  step "grade-$name" uv run --frozen evn-grade grade --scenarios "$(jq -r .scenarios "$grid")" \
    --runs "$out/ho/$name/records" --out "$out/graded/$name"
  # The estimator reads approval-gated runs only and refuses a grid without them, as the
  # admission grid is (rehearsal, 2026-11-19).
  if jq -e '.variants | index("approval_gated")' "$grid" >/dev/null; then
    step "estimate-$name" uv run --frozen evn-analyze estimate \
      --grades "$out/graded/$name/grades.csv" --out "$out/estimates/$name"
  fi
done
step check-gate uv run --frozen python evidence/35/check_gate.py "$out" "$registration" "${grids[@]}"
