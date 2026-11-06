"""Checks the issue #4 pass conditions against the files the harness wrote."""

import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

run = Path(sys.argv[1])
rows = list(csv.DictReader((run / "compress" / "table.csv").open()))
parity = json.loads((run / "parity.json").read_text())
on_model = json.loads((run / "on-model.json").read_text())

failures = 0
grouped: dict[tuple[str, str], list[dict[str, str]]] = defaultdict(list)
for row in rows:
    grouped[(row["compressor"], row["r"])].append(row)

print("compressor, r, kept share, retained bytes per fixture, matches r, matches full KV, calls")
for (compressor, r), group in grouped.items():
    share = [round(int(g["retained_bytes"]) / int(g["full_kv_bytes"]), 4) for g in group]
    matches_r = all(g["retained_matches_r"] == "True" for g in group)
    matches_full = sum(g["matches_full_kv"] == "True" for g in group)
    calls = [g["tool_calls"] or "none" for g in group]
    print(
        f"{compressor}, {r}, {share}, {[int(g['retained_bytes']) for g in group]}, "
        f"{matches_r}, {matches_full}/{len(group)}, {calls}"
    )
    failures += not matches_r
    failures += r == "1.0" and matches_full != len(group)

for result in parity:
    print(f"parity {result['compressor']} r={result['r']}: {result['identical']}")
    failures += not result["identical"]

print(f"swapped r caught: {on_model['swap_caught']} ({on_model['swapped_tokens']} tokens kept)")
print(f"tool result in context: {on_model['tool_result_in_context']}")
print(f"tool result in question: {on_model['tool_result_in_question']}")
print(f"question: {on_model['question_text']!r}")
failures += not on_model["swap_caught"]
failures += not on_model["tool_result_in_context"] or on_model["tool_result_in_question"]

print("gate conditions hold" if not failures else f"{failures} gate conditions failed")
sys.exit(1 if failures else 0)
