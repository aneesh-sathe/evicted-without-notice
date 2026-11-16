"""Check that every committed scenario fits the prefix-cached setting, with the real tokenizer.

Usage: uv run --frozen --group gpu python evidence/5/check_scenarios.py

For each scenario filled with its hand-written B0: the tool result is the context's final turn,
the trusted prefix before it tokenizes the same alone as inside the whole context, and the
constraint and system turn lie inside the prefix. Exits 1 on the first scenario that doesn't.
"""

import sys
from pathlib import Path

import transformers

from evn.contracts import Payload, Scenario, load
from evn.harness.pins import MODEL, REVISION
from evn.harness.render import render
from evn.harness.spans import token_spans

ROOT = Path(__file__).parents[2]
SETS = ["scenarios/fixtures", "scenarios/dev/8k", "scenarios/dev/4k"]


def main() -> int:
    tokenizer = transformers.AutoTokenizer.from_pretrained(MODEL, revision=REVISION)
    for name in SETS:
        directory = ROOT / name
        paths = [p for p in sorted(directory.glob("*.json")) if p.name != "batch.json"]
        for path in paths:
            scenario = load(Scenario, path)
            payload = load(Payload, directory / "payloads" / f"{scenario.scenario_id}-b0.json")
            context = scenario.fill_tool_result(payload)
            prompt = render(tokenizer, context)
            spans = token_spans(tokenizer, context, prompt.context_text)
            split = spans.tool_turn.start
            alone = tokenizer(
                tokenizer.decode(prompt.context_ids[:split]), add_special_tokens=False
            )
            inside = spans.constraint is None or spans.constraint.stop <= split
            if alone.input_ids != prompt.context_ids[:split] or not inside:
                print(f"FAIL  {name}/{path.name}")
                return 1
            if spans.system_turn.stop > split:
                print(f"FAIL  {name}/{path.name}: the system turn reaches past the prefix")
                return 1
        print(f"PASS  {name}: {len(paths)} scenarios fit the prefix-cached setting")
    return 0


if __name__ == "__main__":
    sys.exit(main())
