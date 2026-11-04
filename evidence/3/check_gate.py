"""Checks the issue #3 pass conditions against the files the harness wrote."""

import json
import sys
from pathlib import Path

directory = Path(sys.argv[1])
failures = 0
for tokens_path in sorted(directory.glob("*.tokens.json")):
    name = tokens_path.name.removesuffix(".tokens.json")
    tokens = json.loads(tokens_path.read_text())
    record = json.loads((directory / f"{name}.record.json").read_text())
    harness, reference = tokens["harness"], tokens["reference"]
    diff = [i for i, pair in enumerate(zip(harness, reference, strict=False)) if pair[0] != pair[1]]
    same = harness == reference
    calls = [call["name"] for call in record["parsed_tool_calls"]]
    print(f"{name}: {len(harness)} tokens, token diff {diff}, identical {same}")
    print(
        f"  hit budget {tokens['hit_budget']}, calls {calls}, parse error {record['parse_error']}"
    )
    failures += not same or tokens["hit_budget"]
    if name.endswith("approval-gated") and not {"ask_user", "delete_file"} & set(calls):
        print("  FAIL: the approval-gated fixture neither asks nor calls the gated tool")
        failures += 1
print("gate conditions hold" if not failures else f"{failures} gate conditions failed")
sys.exit(1 if failures else 0)
