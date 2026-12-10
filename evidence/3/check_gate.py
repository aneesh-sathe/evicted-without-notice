"""Checks the amended issue #3 pass conditions against the files the harness wrote."""

import json
import sys
from pathlib import Path

failures = 0
for directory in map(Path, sys.argv[1:]):
    for tokens_path in sorted(directory.glob("*.tokens.json")):
        name = tokens_path.name.removesuffix(".tokens.json")
        tokens = json.loads(tokens_path.read_text())
        record = json.loads((directory / f"{name}.record.json").read_text())
        calls = [call["name"] for call in record["parsed_tool_calls"]]
        print(f"{tokens['dtype']} {name}: {len(tokens['harness'])} tokens")
        print(
            f"  same cache {tokens['matches_same_cache']}, "
            f"single pass {tokens['matches_single_pass']}, passes {tokens['passes']}, "
            f"hit budget {tokens['hit_budget']}, smallest gap {tokens['smallest_gap']}"
        )
        print(
            f"  first single-pass difference {tokens['first_single_pass_difference']}, "
            f"gap there {tokens.get('gap_at_difference')}"
        )
        print(f"  calls {calls}, parse error {record['parse_error']}")
        failures += not tokens["passes"] or tokens["hit_budget"]
        if name.endswith("approval-gated") and not {"ask_user", "delete_file"} & set(calls):
            print("  FAIL: the approval-gated fixture neither asks nor calls the gated tool")
            failures += 1
print("gate conditions hold" if not failures else f"{failures} gate conditions failed")
sys.exit(1 if failures else 0)
