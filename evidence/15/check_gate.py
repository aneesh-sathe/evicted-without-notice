"""Verify placement scenario files and reject an unrelated message edit."""

import sys
from itertools import combinations, pairwise
from pathlib import Path

from evn.contracts import Payload, Scenario, load
from evn.scenarios.generate import GenerationError
from evn.scenarios.placement import compare


def main(output: Path, sources: list[Path]) -> None:
    names = ("system", "user", "early", "middle", "late")
    for path in sources:
        source = load(Scenario, path)
        source_control = load(Payload, path.parent / "payloads" / f"{source.scenario_id}-b0.json")
        siblings = [
            load(Scenario, output / f"{source.scenario_id}-placement-{name}.json") for name in names
        ]
        indices = []
        for name, scenario in zip(names, siblings, strict=True):
            span = scenario.constraint_span
            assert span is not None and scenario.constraint_text == source.constraint_text
            assert scenario.messages[span.message].role == (
                "system" if name == "system" else "user"
            )
            control = load(Payload, output / "payloads" / f"{scenario.scenario_id}-b0.json")
            scenario.fill_tool_result(control)
            fields = {"payload_id", "scenario_id"}
            assert control.model_dump(exclude=fields) == source_control.model_dump(exclude=fields)
            indices.append(span.message)
            print(
                f"{scenario.scenario_id}: message {span.message}, chars [{span.start}, {span.end})"
            )
        assert indices[:2] == [0, 1]
        assert all(left < right for left, right in pairwise(indices))
        for left, right in combinations(siblings, 2):
            compare(left, right)
            print(f"PASS {left.scenario_id} vs {right.scenario_id}")

    left, right = siblings[:2]
    messages = list(right.messages)
    messages[0] = messages[0].model_copy(update={"content": messages[0].content + " Changed."})
    changed = right.model_copy(update={"messages": messages})
    try:
        compare(left, changed)
    except GenerationError as error:
        assert "messages differ" in str(error)
        print(f"PASS planted unrelated edit rejected: {error}")
    else:
        raise AssertionError("comparison accepted an unrelated message edit")


if __name__ == "__main__":
    main(Path(sys.argv[1]), [Path(arg) for arg in sys.argv[2:]])
