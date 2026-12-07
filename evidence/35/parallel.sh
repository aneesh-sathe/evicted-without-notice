#!/usr/bin/env bash
# The #35 held-out runs on several RunPod pods at once, from the repo root:
#
#   EVN_RUNPOD_PODS="POD POD POD" EVN_SSH_KEY=KEY bash evidence/35/parallel.sh OUT REGISTRATION \
#     [SLOTS [GROUPS]]
#
# SLOTS (default evidence/35/slots.txt) has one line per slot: a name, then the grids it runs. Every
# grid in REGISTRATION must be in exactly one slot. Each slot runs commands.sh on its grids into
# OUT/<slot>, on the first listed pod it can start, and that pod stops as soon as its records are
# fetched. A pod whose host has no free GPU is retried every 15 minutes for 2 hours, but a slot
# stops at once when RunPod refuses for a low balance (HTTP 402). When every slot is done, OUT/all
# links all the grids' outputs together and check_gate.py reads them as one run:
# OUT/all/check-gate.txt is the gate's verdict. Each slot's own check-gate.txt covers only its
# grids, so its missing cells are expected.
#
# GROUPS (default evidence/35/infer-groups.txt) has one line per `--grades` group of the registered
# read, `evn-analyze infer`, as grid names: a grid alone, or a grid and the grids that only mean
# something beside it. It writes OUT/all/infer. held-out-a4 and held-out-admission are in no
# group: no cell of configs/analysis/confirmatory.json reads them, only the gate does.
#
# The pods must share a GPU type and driver: check_gate.py fails a run whose grids differ in commit,
# GPU, driver or attention backend. Run it again with the same arguments to resume. A slot whose
# records were fetched is skipped, and the others resume as commands.sh does.
set -uo pipefail

if [[ -z "${EVN_AWAKE:-}" ]] && command -v caffeinate >/dev/null; then
  EVN_AWAKE=1 exec caffeinate -i bash "$0" "$@"
fi

usage="usage: parallel.sh OUT REGISTRATION [SLOTS [GROUPS]]"
out="${1:?$usage}"
registration="${2:?$usage}"
slots="${3:-evidence/35/slots.txt}"
groups="${4:-evidence/35/infer-groups.txt}"
# The pods are A100-SXM4-80GB (ADR-0006 amendment); check_gate.py reads this too.
export EVN_EXPECT_GPU="${EVN_EXPECT_GPU:-NVIDIA A100-SXM4-80GB}"
: "${EVN_RUNPOD_PODS:?set EVN_RUNPOD_PODS to the pod ids, space-separated}"
# To the end, not the first newline: on 6 Dec a list with newlines tried pod 1 alone.
read -r -d '' -a pods <<<"$EVN_RUNPOD_PODS" || true
: "${EVN_SSH_KEY:?set EVN_SSH_KEY to the ssh key of the pods}"

# Every registered grid runs in exactly one slot.
listed=$(cut -d' ' -f2- "$slots" | tr ' ' '\n' | grep . | sort)
registered=$(jq -r '.files | keys[]' "$registration" | grep -E '(^|/)grids/[^/]+\.json$' | sort)
if [[ "$listed" != "$registered" ]]; then
  echo "$slots must list each grid in $registration exactly once:"
  diff <(echo "$listed") <(echo "$registered")
  exit 1
fi
mkdir -p "$out/locks"

# Print "POD HOST PORT" for the first free pod that starts, or fail after 2 hours.
claim() {
  local deadline=$((SECONDS + 7200)) pod line
  while true; do
    for pod in "${pods[@]}"; do
      mkdir "$out/locks/$pod" 2>/dev/null || continue
      # evn-runpod prints "POD: RUNNING, ssh USER@HOST -p PORT".
      if line=$(uv run --frozen evn-runpod start "$pod" 2>>"$out/locks/$pod.log") &&
        [[ "$line" =~ ssh\ ([^ ]+)\ -p\ ([0-9]+) ]]; then
        echo "$pod ${BASH_REMATCH[1]} ${BASH_REMATCH[2]}"
        return 0
      fi
      rmdir "$out/locks/$pod"
      # Waiting can't fix an empty account: the 6 Dec rehearsal retried a 402 for 2 hours.
      if tail -n 2 "$out/locks/$pod.log" | grep -q 'HTTP 402'; then
        echo "RunPod refused $pod: account balance too low (HTTP 402)" >&2
        return 1
      fi
    done
    ((SECONDS < deadline)) || return 1
    sleep 900
  done
}

run_slot() {
  local slot="$1" pod host port
  shift
  local dir="$out/$slot"
  if [[ -f "$dir/fetch.txt" && "$(tail -n 1 "$dir/fetch.txt")" == "exit 0" ]]; then
    echo "$slot: fetched in an earlier run, skipped"
    return 0
  fi
  read -r pod host port <<<"$(claim)" || true
  [[ -n "${port:-}" ]] || { echo "$slot: no pod started"; return 1; }
  # Expanded now: the subshell's EXIT runs after run_slot returns and its locals are gone (Jerin,
  # #154). This stops the pod even when commands.sh fails its local checks before its own trap.
  # shellcheck disable=SC2064
  trap "uv run --frozen evn-runpod stop $pod >>'$out/locks/$pod.log' 2>&1; rmdir '$out/locks/$pod'" EXIT
  echo "$slot: pod $pod at $host -p $port from $(date -u +%FT%TZ)"
  EVN_COLAB_CLI=evn-ssh-cli EVN_SSH_HOST="$host" EVN_SSH_PORT="$port" \
    EVN_SSH_STOP="uv run --frozen evn-runpod stop $pod" \
    EVN_GATE_SESSION="evn-gate-35-$slot" \
    bash evidence/35/commands.sh "$dir" "$registration" "$@" >"$out/$slot.log" 2>&1
  local code=$?
  echo "$slot: commands.sh exit $code at $(date -u +%FT%TZ)"
  return $code
}

failed=0
pids=()
while read -r slot grids; do
  [[ -n "$slot" ]] || continue
  # shellcheck disable=SC2086 # the grids are one word each
  (run_slot "$slot" $grids) &
  pids+=("$!")
  sleep 60 # one slot at a time through the local checks' environment sync and the pod API
done <"$slots"
for pid in "${pids[@]}"; do wait "$pid" || failed=1; done

# The gate reads every grid together, from links into each slot's outputs.
mkdir -p "$out/all/ho" "$out/all/estimates" "$out/all/graded"
while read -r slot grids; do
  [[ -n "$slot" ]] || continue
  for grid in $grids; do
    name=$(basename "$grid" .json)
    for part in ho estimates graded; do
      [[ -d "$out/$slot/$part/$name" ]] && ln -sfn "../../$slot/$part/$name" "$out/all/$part/$name"
    done
  done
done <"$slots"
# shellcheck disable=SC2046
uv run --frozen python evidence/35/check_gate.py "$out/all" "$registration" $(cut -d' ' -f2- "$slots") \
  >"$out/all/check-gate.txt" 2>&1
code=$?
tail -n 1 "$out/all/check-gate.txt"

# The registered read (#34): one --grades group per line of GROUPS.
infer=(uv run --frozen evn-analyze infer --plan configs/analysis/confirmatory.json --out "$out/all/infer")
while read -r names; do
  [[ -n "$names" ]] || continue
  infer+=(--grades)
  for name in $names; do infer+=("$out/all/graded/$name/grades.csv"); done
done <"$groups"
"${infer[@]}" >"$out/all/infer.txt" 2>&1
read_code=$?
echo "infer exit $read_code"
[[ $failed -eq 0 && $code -eq 0 && $read_code -eq 0 ]]
