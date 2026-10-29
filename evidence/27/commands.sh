#!/usr/bin/env bash
# Gate for issue #27, run from the repo root. Fetches the Safety Tax PDF, checks it is the version
# read, confirms the Qwen3-8B model id in the author's repo, and rebuilds the proposal.
# Writes outputs into evidence/27/run/ (or the directory given as $1).
set -uo pipefail

out="${1:-evidence/27/run}"
mkdir -p "$out"
download="$(mktemp -d)"
pdf="$download/kv-cache-safety.pdf"
repo=aryan-cs/kv-cache-safety
commit=e05417187dea

{
  echo "\$ curl -sSL https://aryan-cs.github.io/kv-cache-safety/kv-cache-safety.pdf"
  curl -sSL -o "$pdf" -w "http %{http_code}, %{size_download} bytes, %{content_type}\n" \
    https://aryan-cs.github.io/kv-cache-safety/kv-cache-safety.pdf
  echo "sha256 $(shasum -a 256 "$pdf" | cut -d' ' -f1)"
  echo "expected 772454939676b2caf8849e0169da95ccb448f8d8ab60893617b20f4dc6a86f1f"
  echo "git blob $(git hash-object "$pdf")"
  echo "repo blob at $commit: $(gh api "repos/$repo/contents/docs/kv-cache-safety.pdf?ref=$commit" --jq .sha)"
  echo "last commit touching the PDF: $(gh api "repos/$repo/commits?path=docs/kv-cache-safety.pdf" --jq '.[0].sha[0:12] + " " + .[0].commit.committer.date')"
  echo "\$ curl -sS -o /dev/null -w %{http_code} https://papers.ssrn.com/sol3/papers.cfm?abstract_id=6790518"
  echo "ssrn http $(curl -sS -o /dev/null -w '%{http_code}' 'https://papers.ssrn.com/sol3/papers.cfm?abstract_id=6790518')"
} >"$out/source.txt" 2>&1

{
  echo "Model id behind the paper's Qwen3-8B results (figure label qwen3_5_9b):"
  gh api "repos/$repo/contents/configs/experiments/selectivity_h200_powered_qwen3_5_9b.yaml?ref=$commit" \
    -H "Accept: application/vnd.github.raw" | grep -n -E "model_id|revision|role"
  gh api "repos/$repo/contents/configs/experiments/h200_causal_patch_qwen3_5_9b.yaml?ref=$commit" \
    -H "Accept: application/vnd.github.raw" | grep -n -E "model_id|revision"
} >"$out/model-id.txt" 2>&1

{
  echo "\$ tectonic -X compile --outdir proposal proposal/evicted_without_notice_v2.tex"
  tectonic -X compile --outdir proposal proposal/evicted_without_notice_v2.tex
  echo "exit $?"
} >"$out/proposal-build.txt" 2>&1

rm -rf "$download"
cat "$out/source.txt"
tail -n 1 "$out/proposal-build.txt"
