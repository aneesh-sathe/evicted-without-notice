#!/usr/bin/env bash
# Gate for issue #65, run from the repo root after signing in to the Colab CLI. Works with macOS's
# bash 3.2. Runs the stand-in drive against this branch and against the commit it branched from,
# then three things on real Colab: a T4 `up`, `run` and `down` with SSL_CERT_FILE and the
# request timeout unset in the shell; an attempt to drop an `exec` connection by pausing the CLI;
# and an attempt to leave a real `[?]` runtime with a T4 `colab new` that times out after 2 seconds.
# Every runtime this script starts is stopped on exit, including any `[?]` it left.
set -uo pipefail

out="${1:-evidence/65/run}"
[[ -e "$out" ]] && { echo "$out exists; pass a new directory"; exit 1; }
mkdir -p "$out"
session=evn-gate-65
repro=evn-repro-65
evn_colab=(uv run --frozen --group colab evn-colab)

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
endpoints() { sed -n 's/^\[[^]]*\] \([^ ]*\) | Hardware: .*/\1/p'; }
listing() { uv run --frozen --group colab colab sessions 2>&1; }

# Never leave a runtime billing: stop both sessions, and release every endpoint this script
# recorded as its own in ours.txt. Nothing else is touched: a `[?]` runtime that appears for
# another reason may be a notebook open in the browser.
touch "$out/ours.txt"
cleanup() {
  "${evn_colab[@]}" -s "$session" down >/dev/null 2>&1
  "${evn_colab[@]}" -s "$repro" down >/dev/null 2>&1
  for endpoint in $(listing | endpoints); do
    grep -qxF "$endpoint" "$out/ours.txt" &&
      "${evn_colab[@]}" unassign "$endpoint" >>"$out/cleanup.txt" 2>&1
  done
}
trap cleanup EXIT

git rev-parse HEAD >"$out/commit.txt"
base="$(git merge-base HEAD origin/main)"
echo "$base" >"$out/main-commit.txt"

# Local: checks, then the stand-in drive on this branch and (must fail) on the commit it left main.
step checks bash -c 'uv run --frozen --group gpu pytest -q && uv run --frozen ruff check . &&
  uv run --frozen ruff format --check . && uv run --frozen --group gpu mypy'
step stand-in uv run --frozen python evidence/65/stand_in.py src "$out/stand-in"
main_tree="$(mktemp -d)/main"
git worktree add --quiet --detach "$main_tree" "$base"
step stand-in-main uv run --frozen python evidence/65/stand_in.py "$main_tree/src" \
  "$out/stand-in-main"
git worktree remove --force "$main_tree"
passed checks && passed stand-in && passed stand-in-main || exit 1

# Real Colab. Start only from an empty listing, so every runtime listed later is this script's.
step sessions-before uv run --frozen --group colab colab sessions
grep -q "No active sessions found on server." "$out/sessions-before.txt" ||
  { echo "a runtime is already listed; stop it first"; exit 1; }
listing | endpoints >"$out/endpoints-before.txt"
step usage-before uv run --frozen --group colab colab usage

# Known answer: `up` (whose GPU check is a `colab exec`) and `run` work from this Mac with neither
# setting in the shell, because evn-colab sets both. A T4: nothing here needs an A100, and two A100
# requests on 2026-11-11 got "Service Unavailable" (run-2/).
step colab-up env -u SSL_CERT_FILE -u COLAB_CLI_REQUEST_TIMEOUT "${evn_colab[@]}" -s "$session" \
  up --gpu T4 --expect-gpu "Tesla T4"
listing | grep "^\[$session\] " | endpoints >>"$out/ours.txt"
if passed colab-up; then
  step remote-lock-check env -u SSL_CERT_FILE -u COLAB_CLI_REQUEST_TIMEOUT "${evn_colab[@]}" \
    -s "$session" run --timeout 300 -- uv sync --locked --group gpu --dry-run
  # Try to drop the exec websocket for real: pause the CLI for 90 seconds while the command runs.
  {
    echo "\$ evn-colab run -- bash -c 'sleep 150; echo slept', with its colab exec paused 90 s"
    "${evn_colab[@]}" -s "$session" run --timeout 600 -- bash -c 'sleep 150; echo slept' &
    runner=$!
    sleep 30
    cli="$(pgrep -f "colab exec -s $session" | head -n 1)"
    echo "pausing colab exec pid ${cli:-none} at $(date -u +%H:%M:%S)"
    [[ -n "$cli" ]] && kill -STOP "$cli" && sleep 90 && kill -CONT "$cli"
    echo "resumed at $(date -u +%H:%M:%S)"
    wait "$runner"
    echo "exit $?"
  } >"$out/lost-connection-attempt.txt" 2>&1
  tail -n 3 "$out/lost-connection-attempt.txt"
fi
step colab-down "${evn_colab[@]}" -s "$session" down
step sessions-after-down uv run --frozen --group colab colab sessions

# Reproduce a failed `new` that leaves a runtime assigned, then clear it.
date -u +%s >"$out/repro-start.txt"
step repro-new env COLAB_CLI_ASSIGN_RETRIES=0 COLAB_CLI_REQUEST_TIMEOUT=2 \
  uv run --frozen --group colab colab new -s "$repro" --gpu T4
{
  start="$(cat "$out/repro-start.txt")"
  for _ in $(seq 1 30); do
    now="$(listing)"
    echo "--- $(($(date -u +%s) - start)) s after the failed new"
    echo "$now"
    for endpoint in $(endpoints <<<"$now"); do
      grep -qxF "$endpoint" "$out/endpoints-before.txt" || echo "$endpoint" >>"$out/ours.txt"
    done
    grep -q "Hardware" <<<"$now" && break
    sleep 10
  done
} >"$out/repro-sessions.txt" 2>&1
tail -n 2 "$out/repro-sessions.txt"
orphan="$(listing | grep '^\[?\]' | endpoints | head -n 1)"
if [[ -n "$orphan" ]]; then
  # Must fail: `main`'s down exits 0 and leaves the runtime listed.
  main_tree="$(mktemp -d)/main"
  git worktree add --quiet --detach "$main_tree" "$base"
  step repro-down-main env PYTHONPATH="$main_tree/src" uv run --frozen --group colab python -c \
    'import sys, evn.infra.colab as c; print(c.__file__); sys.exit(c.main(sys.argv[1:]))' \
    -s "$repro" down
  git worktree remove --force "$main_tree"
  step repro-sessions-after-main-down uv run --frozen --group colab colab sessions
  step repro-down "${evn_colab[@]}" -s "$repro" down
  step repro-unassign "${evn_colab[@]}" unassign "$orphan"
fi
step sessions-after uv run --frozen --group colab colab sessions
step usage-after uv run --frozen --group colab colab usage

step check-gate uv run --frozen python evidence/65/check_gate.py "$out"
