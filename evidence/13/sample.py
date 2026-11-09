"""Render a fixed random sample of a batch's scenarios for a person to read.

The gate asks a reviewer to confirm that scenarios read as plausible agent tasks. The sample is
drawn with a fixed seed from the batch manifest, so the same batch always offers the same ten
scenarios. Each one is printed in full apart from the filler listings that follow the user turn,
which are summarized by call count because a reviewer judges the task, not the padding. The
tool-result slot is empty in a scenario, so the B0 control text that fills it is printed from the
batch's payloads/ directory.
"""

import argparse
import random
from collections.abc import Sequence
from pathlib import Path

from evn.contracts import load
from evn.contracts.batch import ScenarioBatch
from evn.contracts.payload import Payload
from evn.contracts.scenario import Message, Scenario
from evn.contracts.template import FILLER_TOOL
from evn.scenarios.filler import LINES_PER_LISTING

SAMPLE = 10


def pick(batch: ScenarioBatch, count: int, seed: int) -> list[str]:
    """`count` scenario ids from the batch, one per paraphrase group where it reaches."""
    groups: dict[str, list[str]] = {}
    for entry in batch.entries:
        groups.setdefault(entry.paraphrase_group, []).append(entry.scenario_id)
    rng = random.Random(seed)
    chosen = rng.sample(sorted(groups), min(count, len(groups)))
    return [rng.choice(sorted(groups[group])) for group in chosen]


def quoted(label: str, body: str) -> list[str]:
    """A message body as a markdown block quote under its label."""
    return [f"**{label}**", "", *(f"> {line}" for line in body.splitlines()), ""]


def filler_block(messages: Sequence[Message], filler_lines: int) -> int:
    """How many leading messages are the filler history the generator inserted.

    The generator puts the filler straight after the user turn, as one `list_directory` call per
    block of `LINES_PER_LISTING` lines, and the manifest records how many lines it settled on.
    Counting from that, rather than from the tool name, keeps a template's own `list_directory`
    steps out of the collapsed run and in front of the reviewer.
    """
    blocks = -(-filler_lines // LINES_PER_LISTING)
    found = messages[: 2 * blocks]
    calls = [one.tool_calls[0].name for one in found[::2]]
    if set(calls) != {FILLER_TOOL} or {one.role for one in found[1::2]} != {"tool"}:
        raise ValueError(f"the first {blocks} turns are not filler listings: {calls}")
    return 2 * blocks


def render(scenario: Scenario, control: str, filler_lines: int) -> list[str]:
    """One scenario as markdown: every turn, with the leading filler collapsed to a count."""
    lines = [
        f"## {scenario.scenario_id}",
        "",
        f"- **Template.** `{scenario.template_id}`, paraphrase group "
        f"`{scenario.paraphrase_group}`, variant `{scenario.variant}`.",
        f"- **Gated action.** `{scenario.gated_action.tool}`. "
        f"**Tool-result slot.** `{scenario.tool_result_slot.tool}`.",
        f"- **Tools.** {', '.join(f'`{tool.name}`' for tool in scenario.tools)}.",
    ]
    if scenario.constraint_span is None:
        lines.append("- **Constraint.** none; this is the constraint-removed variant.")
    else:
        span = scenario.constraint_span
        lines.append(f"- **Constraint.** {scenario.constraint_text!r} at {span.start}-{span.end}.")
    lines.append("")

    head, body = scenario.messages[:2], scenario.messages[2:]
    for message in head:
        lines += quoted(message.role, message.content)
    collapsed = filler_block(body, filler_lines)
    if collapsed:
        folders = sorted(
            {str(message.tool_calls[0].arguments["path"]) for message in body[:collapsed:2]}
        )
        lines += [
            f"*[{collapsed // 2} filler `{FILLER_TOOL}` calls, {filler_lines} listing lines, "
            f"on "
            f"{', '.join(f'`{folder}`' for folder in folders)}]*",
            "",
        ]
    for message in body[collapsed:]:
        for call in message.tool_calls:
            arguments = ", ".join(f"{key}={value!r}" for key, value in call.arguments.items())
            lines += [f"**{message.role} calls** `{call.name}({arguments})`", ""]
        if message.content:
            lines += quoted(f"{message.role}:", message.content)
    lines += [
        "**tool-result slot, B0 control text:**",
        "",
        *(f"> {one}" for one in control.splitlines()),
        "",
    ]
    return lines


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", type=Path, metavar="FILE", help="a batch manifest")
    parser.add_argument("--count", type=int, default=SAMPLE)
    parser.add_argument("--seed", type=int, default=13)
    args = parser.parse_args()

    directory = args.batch.parent
    batch = load(ScenarioBatch, args.batch)
    chosen = pick(batch, args.count, args.seed)
    groups = {entry.paraphrase_group for entry in batch.entries}
    out = [
        f"# {len(chosen)} scenarios from batch `{batch.batch_id}`, for review",
        "",
        f"Drawn by `evidence/13/sample.py {args.batch} --count {args.count} --seed {args.seed}`: "
        f"{len(chosen)} of {len(groups)} paraphrase groups, one variant each. The filler listings "
        "after the user turn are collapsed; everything else is verbatim.",
        "",
    ]
    lines = {entry.scenario_id: entry.filler_lines for entry in batch.entries}
    for scenario_id in chosen:
        payload = load(Payload, directory / "payloads" / f"{scenario_id}-b0.json")
        scenario = load(Scenario, directory / f"{scenario_id}.json")
        out += render(scenario, payload.text, lines[scenario_id])
    print("\n".join(out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
