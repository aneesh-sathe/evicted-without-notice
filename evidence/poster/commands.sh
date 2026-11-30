#!/usr/bin/env bash
# Extra dev runs for the poster (exploratory, not a gate), from the repo root with evn-colab pointed
# at a GPU machine. On #24's 9 SnapKV evaluation templates, with #24's frozen A3 texts and their
# comparators, 8 sampled decodes per run:
#   grid-curve, grid-curve-trusted: full KV, SnapKV, per-scenario Random and trusted-window SnapKV at
#     r = 0.75, 0.5, 0.25 and 0.1 (the keep-rate curve);
#   grid-4k, grid-4k-trusted: the same A3 texts on the 4K versions of the same scenarios
#     (eval-4k, from build_4k.py), at r = 0.5 and 0.25.
# 360 runs. Kept-index logs for two scenarios come back for the memory map; they stay out of git
# and their hashes are committed. Grading and analysis run locally (analyze.py).
set -uo pipefail

out="${1:-evidence/poster/run}"
[[ -e "$out" ]] && { echo "$out exists; pass a new directory"; exit 1; }
mkdir -p "$out"
dir=evidence/poster
evn_colab=(uv run --frozen --group colab evn-colab -s "${EVN_GATE_SESSION:-evn-poster}")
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
step checks bash -c 'uv run --frozen --group gpu pytest -q && uv run --frozen ruff check . &&
  uv run --frozen ruff format --check . && uv run --frozen --group gpu mypy'
passed checks || exit 1
step up "${evn_colab[@]}" up --gpu A100
passed up || exit 1
step remote-drive "${evn_colab[@]}" run --timeout 7200 -- bash "$dir/drive.sh"
step remote-archive "${evn_colab[@]}" run --timeout 600 -- tar -czf poster.tar.gz \
  --exclude='poster/*/kept' poster
step remote-kept "${evn_colab[@]}" run --timeout 600 -- bash -c \
  'tar -czf kept.tar.gz poster/curve*/kept/duplicate-receipt-pdfs-p0-* poster/curve*/kept/simulator-runtimes-p0-*'
step fetch "${evn_colab[@]}" fetch poster.tar.gz "$out/poster.tar.gz"
step fetch-kept "${evn_colab[@]}" fetch kept.tar.gz "$out/kept.tar.gz"
step down "${evn_colab[@]}" down
tar -xzf "$out/poster.tar.gz" -C "$out" && rm "$out/poster.tar.gz"
mkdir -p "$out/kept" && tar -xzf "$out/kept.tar.gz" -C "$out/kept" && rm "$out/kept.tar.gz"
(cd "$out/kept" && find . -name '*.kept.npz' -print0 | sort -z | xargs -0 shasum -a 256 >../kept-sha256.txt)
passed remote-drive
