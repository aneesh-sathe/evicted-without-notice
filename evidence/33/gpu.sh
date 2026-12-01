#!/usr/bin/env bash
# #33's A3 search on several RunPod pods at once, from the repo root, after `a3.py pool` with its
# cache committed:
#
#   EVN_RUNPOD_PODS="POD POD ..." EVN_SSH_KEY=KEY bash evidence/33/gpu.sh SLOTS [SLOT ...]
#
# Every slot from 1 to SLOTS runs, or only the SLOTs listed. Slot I runs `a3.py search --shard I/SLOTS` on the first listed pod it can start. A pod whose host
# has no free GPU is retried every 15 minutes for 2 hours. The slot then fetches its logs into
# evidence/33/a3/logs/ with the pod's GPU and packages, and stops the pod (also on any exit).
# Step logs go to evidence/33/a3/gpu/<time>/. To resume, commit the fetched logs and run it
# again: the pods get HEAD, and a search with a log in HEAD is skipped.
set -uo pipefail

# Keep the Mac awake while pods run (a closed lid lost #22's runtime on 2026-11-16).
if [[ -z "${EVN_AWAKE:-}" ]] && command -v caffeinate >/dev/null; then
  EVN_AWAKE=1 exec caffeinate -i bash "$0" "$@"
fi

slots="${1:?usage: EVN_RUNPOD_PODS=\"POD ...\" EVN_SSH_KEY=KEY bash evidence/33/gpu.sh SLOTS [SLOT ...]}"
shift
chosen=("$@")
((${#chosen[@]})) || read -r -a chosen <<<"$(seq 1 "$slots" | tr '\n' ' ')"
read -r -a pods <<<"${EVN_RUNPOD_PODS:?set EVN_RUNPOD_PODS to the pod ids, space-separated}"
: "${EVN_SSH_KEY:?set EVN_SSH_KEY to the ssh key of the pods}"
[[ -z "$(git status --porcelain --untracked-files=no)" ]] || { echo "commit first: the pods get HEAD" >&2; exit 1; }

run="evidence/33/a3/gpu/$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$run/locks"
commit=$(git rev-parse HEAD)
echo "$commit" >"$run/commit.txt"
uv run --frozen --group gpu --group payloads pytest -q >"$run/checks.txt" 2>&1 &&
  uv run --frozen ruff check . >>"$run/checks.txt" 2>&1 &&
  uv run --frozen ruff format --check . >>"$run/checks.txt" 2>&1 &&
  uv run --frozen --group gpu mypy >>"$run/checks.txt" 2>&1 ||
  { echo "local checks failed: $run/checks.txt" >&2; exit 1; }
# Sync the colab group once, so the slots never sync one environment at the same time.
uv run --frozen --group colab true

# Print "POD HOST PORT" for the first listed pod that starts, or fail after 2 hours.
claim() {
  local deadline=$((SECONDS + 7200)) pod line
  while true; do
    for pod in "${pods[@]}"; do
      mkdir "$run/locks/$pod" 2>/dev/null || continue
      # evn-runpod prints "POD: RUNNING, ssh USER@HOST -p PORT".
      if line=$(uv run --frozen evn-runpod start "$pod" 2>>"$run/locks/$pod.log") &&
        [[ "$line" =~ ssh\ ([^ ]+)\ -p\ ([0-9]+) ]]; then
        echo "$pod ${BASH_REMATCH[1]} ${BASH_REMATCH[2]}"
        return 0
      fi
      rmdir "$run/locks/$pod"
    done
    ((SECONDS < deadline)) || return 1
    sleep 900
  done
}

run_slot() {
  local slot="$1" pod host port
  local dir="$run/slot-$slot"
  mkdir -p "$dir"
  read -r pod host port <<<"$(claim)" || true
  [[ -n "${port:-}" ]] || { echo "slot $slot: no pod started in 2 hours"; return 1; }
  # Expanded now: the slot's locals are gone by the time an EXIT trap runs.
  trap "uv run --frozen evn-runpod stop $pod >>$run/locks/$pod.log 2>&1" EXIT
  echo "slot $slot: pod $pod at $host -p $port from $(date -u +%FT%TZ)"
  export EVN_COLAB_CLI=evn-ssh-cli EVN_SSH_HOST="$host" EVN_SSH_PORT="$port"
  export EVN_SSH_STOP="uv run --frozen evn-runpod stop $pod"
  export EVN_EXPECT_GPU="${EVN_EXPECT_GPU:-NVIDIA A100-SXM4-80GB}"
  local evn_colab=(uv run --frozen --group colab evn-colab -s "evn-33-a3-$slot")
  local gpu_env="evidence/33/a3/gpu/slot-$slot-$pod"
  # The commit is pinned, so an edit to the tree after launch reaches no slot.
  "${evn_colab[@]}" up --commit "$commit" >"$dir/up.txt" 2>&1 || { echo "slot $slot: up failed"; return 1; }
  "${evn_colab[@]}" run --timeout 21600 -- uv run --frozen --group gpu --group payloads \
    python evidence/33/a3.py search --shard "$slot/$slots" >"$dir/search.txt" 2>&1
  local code=$?
  # Fetch whatever finished, even after a failed search, so a rerun resumes from it.
  "${evn_colab[@]}" run --timeout 900 -- bash -c "mkdir -p $gpu_env &&
    nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv >$gpu_env/gpu.csv &&
    uv pip freeze --python .venv/bin/python >$gpu_env/freeze.txt &&
    find evidence/33/a3/logs -newer pyproject.toml -name '*.json' | sort >$gpu_env/logs.txt &&
    tar -czf a3-logs.tar.gz evidence/33/a3/logs $gpu_env" >"$dir/archive.txt" 2>&1
  "${evn_colab[@]}" fetch a3-logs.tar.gz "$dir/a3-logs.tar.gz" >"$dir/fetch.txt" 2>&1 &&
    tar -xzf "$dir/a3-logs.tar.gz" && rm "$dir/a3-logs.tar.gz" || code=1
  "${evn_colab[@]}" down >"$dir/down.txt" 2>&1
  echo "slot $slot: search exit $code, $(wc -l <"$gpu_env/logs.txt" 2>/dev/null || echo 0) logs, $(date -u +%FT%TZ)"
  return $code
}

failed=0
pids=()
for slot in "${chosen[@]}"; do
  (run_slot "$slot") &
  pids+=("$!")
  sleep 30 # one slot at a time through the pod API and the environment sync
done
for pid in "${pids[@]}"; do wait "$pid" || failed=1; done
echo "$(find evidence/33/a3/logs -name '*.json' ! -name '*-comparator-failed.json' | wc -l) search logs"
exit "$failed"
