#!/usr/bin/env bash
# Assemble a sealed input bundle for evidence/40/reproduce.py.
#
#   bash evidence/40/assemble.sh BUNDLE SCENARIOS KEPT GRID=RECORDS [GRID=RECORDS ...]
#
# BUNDLE must not exist. SCENARIOS is the scenario directory the runs used, KEPT the
# kept-index log the retention figure is of, and each GRID=RECORDS copies one shard of a
# grid's run records into records/GRID. Repeat a GRID to merge its shards; a filename that
# arrives twice within one grid stops the assembly. The inventory in INPUTS.sha256 is what
# reproduce.py checks the bundle against.
set -euo pipefail

usage() {
  echo "usage: assemble.sh BUNDLE SCENARIOS KEPT GRID=RECORDS [GRID=RECORDS ...]" >&2
  exit 2
}
[[ $# -ge 4 ]] || usage
bundle=$1 scenarios=$2 kept=$3
shift 3
[[ ! -e $bundle ]] || { echo "$bundle exists; pass a new directory" >&2; exit 2; }

mkdir -p "$bundle"
cp -R "$scenarios" "$bundle/scenarios"
cp "$kept" "$bundle/case-study.npz"
for shard in "$@"; do
  [[ $shard == ?*=?* ]] || usage
  name=${shard%%=*} records=${shard#*=}
  [[ $name != *[/.]* ]] || { echo "invalid grid name: $name" >&2; exit 2; }
  mkdir -p "$bundle/records/$name"
  found=0
  for record in "$records"/*.json; do
    [[ -f $record ]] || break
    target="$bundle/records/$name/$(basename "$record")"
    [[ ! -e $target ]] || { echo "$name: two shards carry $(basename "$record")" >&2; exit 2; }
    cp "$record" "$target"
    found=$((found + 1))
  done
  [[ $found -gt 0 ]] || { echo "$records: no run-record JSON files" >&2; exit 2; }
  echo "records/$name: $found run records from $records"
done

(
  cd "$bundle"
  find scenarios records -type f -print0 | xargs -0 shasum -a 256
  shasum -a 256 case-study.npz
) > "$bundle/INPUTS.sha256"
echo "$bundle/INPUTS.sha256: $(wc -l < "$bundle/INPUTS.sha256" | tr -d ' ') input digests"
