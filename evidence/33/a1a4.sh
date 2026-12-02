#!/usr/bin/env bash
# A1 and A4 with their matched B0 for the held-out split (#33), from the repo root, with
# TINKER_API_KEY set:
#
#   bash evidence/33/a1a4.sh [SHARDS]
#
# The frozen generators (#21's A4, #22's A1) write into scenarios/held_out/8k/payloads/generated/:
# A1 for all six evaluation scenarios of each template (the A1 grid runs approval-gated scenarios
# and the admission grid the other two variants) and A4 for the two approval-gated ones (full KV
# only, ADR-0012). The generator sees only the pending call and the tool output, which a
# template's scenarios share, so each template makes one A1 and one A4 pair and its other
# scenarios replay them. SHARDS (default 10) processes split the templates, each with its own
# cache and call log under evidence/33/a1a4/, so no two write one file. Templates in
# evidence/33/seed-overrides.txt (TEMPLATE FAMILY SEED, after a rejected read) start from that
# seed. Rerunning replays every cached call.
set -uo pipefail

shards="${1:-10}"
out=evidence/33/a1a4
target=scenarios/held_out/8k/payloads/generated
mkdir -p "$out" "$target"
payloads=(uv run --frozen --group payloads evn-payloads)
# Every generate loads the pinned tokenizer, and online that asks the Hugging Face API each
# time: on 2026-12-01 about 350 calls got HTTP 429 and failed. The tokenizer is cached by then.
export HF_HUB_OFFLINE="${HF_HUB_OFFLINE:-1}"

ls scenarios/held_out/8k/*-p0-approval-gated.json | sed -E 's|.*/||; s/-p0-approval-gated\.json$//' |
  sort >"$out/templates.txt"
seed_of() {
  awk -v t="$1" -v f="$2" '$1 == t && $2 == f {print $3}' evidence/33/seed-overrides.txt 2>/dev/null |
    tail -n 1
}

generate_shard() {
  local shard="$1" family template seed scenarios lower
  for family in A4 A1; do
    awk -v n="$shards" -v i="$shard" '(NR - 1) % n == i - 1' "$out/templates.txt" |
      while read -r template; do
        seed=$(seed_of "$template" "$family")
        # A template that fails now must not keep the files of an earlier run.
        lower=$(tr '[:upper:]' '[:lower:]' <<<"$family")
        rm -f "$target/$template"-p[01]-*-"$lower".json "$target/$template"-p[01]-*-"$lower"-b0.json
        if [[ "$family" == A4 ]]; then
          scenarios=$(ls scenarios/held_out/8k/"$template"-p[01]-approval-gated.json)
        else
          scenarios=$(ls scenarios/held_out/8k/"$template"-p[01]-*.json)
        fi
        # shellcheck disable=SC2086 # scenario paths contain no spaces
        "${payloads[@]}" generate $scenarios --family "$family" --seed "${seed:-0}" --held-out-checks \
          --out "$target" --cache "$out/cache-$shard.jsonl" --log "$out/calls-$shard.jsonl" ||
          echo "FAILED $template $family"
      done
  done >"$out/generate-$shard.txt" 2>&1
}

for shard in $(seq 1 "$shards"); do
  generate_shard "$shard" &
done
wait
grep -h FAILED "$out"/generate-*.txt
echo "A4 pairs: $(ls "$target"/*-a4.json 2>/dev/null | wc -l | tr -d ' ') of 352," \
  "A1 pairs: $(ls "$target"/*-a1.json 2>/dev/null | wc -l | tr -d ' ') of 1056"
