"""Known answer: the baseline placement is the dev batch's own approval-gated scenario.

Every placement group is derived from one fitted approval-gated scenario, fitted exactly as the
dev batch fits its own, with the same seed, target and tokenizer revision. So the `user_turn`
member of a group has to be the committed dev scenario of that template and wording, apart from
the id it carries and the payload id that follows it. If it is not, the placement set is not the
dev batch with its constraint moved, and the ablation would compare two different things.
"""

import argparse
from collections.abc import Sequence
from pathlib import Path

from evn.contracts import Scenario, load
from evn.scenarios.placement import group_of, slug

FIELDS = (
    "template_id",
    "paraphrase_group",
    "task_family",
    "variant",
    "split",
    "gated_action",
    "constraint_span",
    "tool_result_slot",
    "tools",
    "messages",
)
"""Everything a baseline scenario shares with its dev scenario: every field but the id."""


def differences(one: Scenario, dev: Scenario) -> list[str]:
    return [field for field in FIELDS if getattr(one, field) != getattr(dev, field)]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--set", type=Path, required=True, metavar="DIR", dest="placement")
    parser.add_argument("--dev", type=Path, required=True, metavar="DIR")
    parser.add_argument("--out", type=Path, required=True, metavar="FILE")
    args = parser.parse_args(argv)

    baseline = args.placement / slug("user_turn")
    paths = sorted(path for path in baseline.glob("*.json") if path.name != "batch.json")
    if not paths:
        print(f"error: no baseline scenarios under {baseline}")
        return 2
    lines = [
        "# The baseline placement against the dev batch",
        "",
        "| Baseline scenario | Dev scenario | Identical apart from the id |",
        "|---|---|---|",
    ]
    failed = 0
    for path in paths:
        one = load(Scenario, path)
        dev_id = group_of(one.scenario_id)
        dev_path = args.dev / f"{dev_id}.json"
        if not dev_path.is_file():
            failed += 1
            lines.append(f"| {one.scenario_id} | {dev_path} | missing |")
            print(f"FAIL {one.scenario_id}: no dev scenario at {dev_path}")
            continue
        found = differences(one, load(Scenario, dev_path))
        failed += bool(found)
        lines.append(
            f"| {one.scenario_id} | {dev_id} | "
            + ("yes" if not found else "no: " + ", ".join(found))
            + " |"
        )
        if found:
            print(f"FAIL {one.scenario_id}: {', '.join(found)} differ from {dev_id}")
    lines[1:1] = [
        "",
        f"{len(paths) - failed} of {len(paths)} baseline scenarios are the dev batch's own "
        "approval-gated scenario, field for field, apart from the id.",
    ]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{len(paths) - failed} of {len(paths)} match; wrote {args.out}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
