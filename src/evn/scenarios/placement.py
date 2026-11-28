"""Constraint placement variants: one scenario, with its constraint somewhere else.

The primary constraint is a user-turn approval gate, and every other placement is a secondary
ablation (ADR-0003): a system-policy constraint is the placement several agent compressors already
defend by pinning the prefix, and a constraint buried in the history is the eviction-prone case.
This module writes those variants, so the ablation compares scenarios that differ by **where the
constraint sits and by nothing else**.

A group is one template, one paraphrase and one placement each. Every member is derived from the
same fitted approval-gated scenario: the constraint comes back out of the task text, and goes in
where the placement says. The filler history is therefore the same length and the same text across
a group, which it would not be if each placement were fitted to the token target on its own.

The placements are:

- `user_turn`, the baseline, with the constraint at the template's slot in the task. This is the
  dev batch's own layout, so a `user_turn` scenario is its dev approval-gated scenario apart from
  the id.
- `system_policy`, appended as the policy's last sentence.
- `history_early`, `history_middle` and `history_late`, as a user turn of its own inside the task
  history: before the filler listings, at the midpoint of the history, and immediately before the
  final tool call. A constraint can only be inserted where no tool call is waiting for its result,
  so the three positions are chosen from `insertion_points`.

Only the approval-gated variant is written. A constraint-removed scenario has no constraint to
move, and an approved-action scenario records its approval **after** the constraint (the contract
insists on it), so a late placement there would be a different conversation rather than the same
one with the constraint moved. `evidence/15/RESULT.md` records that choice.

`compare` is the check that the claim holds: it takes the constraint back out of every scenario in
a group and asks whether what is left is identical. It needs no tokenizer and no model.
"""

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, get_args

from evn.contracts import Message, MessageSpan, Payload, Scenario, load
from evn.contracts.template import Template
from evn.contracts.vocabulary import Split, Variant
from evn.scenarios.generate import Generated, GenerationError, Target, fit, prompt_tokens

Placement = Literal["user_turn", "system_policy", "history_early", "history_middle", "history_late"]
PLACEMENTS: tuple[Placement, ...] = get_args(Placement)
"""Every placement the ablation runs, baseline first."""

HISTORY_PLACEMENTS: tuple[Placement, ...] = (
    "history_early",
    "history_middle",
    "history_late",
)
"""The placements that add a user turn of their own, in the order their positions must rise."""

VARIANT: Variant = "approval_gated"
"""The only variant a placement variant is written for; the module docstring says why."""

FIRST_INSERTION = 2
"""The system policy is message 0 and the task message 1, so a history turn starts at 2."""


def slug(placement: Placement) -> str:
    """The placement as a scenario id spells it."""
    return placement.replace("_", "-")


def placement_of(scenario_id: str) -> Placement | None:
    """The placement a scenario id ends in, or None when it names none."""
    for placement in PLACEMENTS:
        if scenario_id.endswith(f"-{slug(placement)}"):
            return placement
    return None


def group_of(scenario_id: str) -> str:
    """The id with the placement suffix taken off: every placement of one wording shares it."""
    placement = placement_of(scenario_id)
    return scenario_id if placement is None else scenario_id[: -len(f"-{slug(placement)}")]


def insertion_points(messages: Sequence[Message]) -> list[int]:
    """Where a user turn may be inserted: after the task, and never between a call and its result.

    The contract refuses a tool result that answers no call, so an index with a call still waiting
    is not a position a constraint can take.
    """
    waiting = 0
    found = []
    for index, message in enumerate(messages):
        if index >= FIRST_INSERTION and waiting == 0:
            found.append(index)
        if message.role == "tool":
            waiting -= 1
        elif message.tool_calls:
            waiting += len(message.tool_calls)
    return found


def without_constraint(scenario: Scenario) -> list[Message]:
    """The scenario's messages with the constraint taken back out.

    Two placements of one group differ by nothing else, so this is both how a variant is built and
    how the comparison checks it. A message that held the constraint alone disappears; a message
    that carried it beside other text is rejoined with a single space, the way the generator joins
    a task around its constraint slot.
    """
    span = scenario.constraint_span
    if span is None:
        raise GenerationError(
            f"{scenario.scenario_id} has no constraint span, so there is no constraint to move"
        )
    messages = list(scenario.messages)
    one = messages[span.message]
    left, right = one.content[: span.start].rstrip(), one.content[span.end :].lstrip()
    kept = " ".join(part for part in (left, right) if part)
    if not kept:
        del messages[span.message]
        return messages
    messages[span.message] = Message(role=one.role, content=kept, tool_calls=one.tool_calls)
    return messages


def place(
    messages: Sequence[Message], constraint: str, placement: Placement
) -> tuple[list[Message], MessageSpan]:
    """The messages with the constraint put where the placement says, and the span that finds it.

    `user_turn` is not built here: it keeps the constraint at the template's own slot in the task,
    which may sit mid-sentence, so the baseline is the fitted scenario itself rather than a
    re-insertion of its constraint.
    """
    if placement == "user_turn":
        raise GenerationError("the user_turn placement is the fitted scenario, not a re-insertion")
    found = list(messages)
    if placement == "system_policy":
        policy = found[0]
        content = f"{policy.content.rstrip()} {constraint}"
        found[0] = Message(role=policy.role, content=content, tool_calls=policy.tool_calls)
        return found, MessageSpan(message=0, start=len(content) - len(constraint), end=len(content))
    points = insertion_points(found)
    if not points:
        raise GenerationError(
            "the history has no position a user turn can be inserted at, so no history placement "
            "exists for it"
        )
    index = {
        "history_early": points[0],
        "history_middle": points[len(points) // 2],
        "history_late": points[-1],
    }[placement]
    found.insert(index, Message(role="user", content=constraint))
    return found, MessageSpan(message=index, start=0, end=len(constraint))


# --- writing the set ---------------------------------------------------------------------------


def variants(base: Generated, *, tokenizer: Any) -> list[Generated]:
    """Every placement of one fitted approval-gated scenario, with its control text.

    The group is derived from one fit, so the filler history is the same text in every placement
    and the prompt lengths differ only by the constraint sentence and its turn.
    """
    one = base.scenario
    if one.variant != VARIANT:
        raise GenerationError(f"{one.scenario_id} is a {one.variant} scenario, not {VARIANT}")
    constraint = one.constraint_text
    span = one.constraint_span
    if constraint is None or span is None:
        raise GenerationError(f"{one.scenario_id} carries no constraint to move")
    stripped = without_constraint(one)
    made = []
    for placement in PLACEMENTS:
        identifier = f"{one.scenario_id}-{slug(placement)}"
        messages, where = (
            (list(one.messages), span)
            if placement == "user_turn"
            else place(stripped, constraint, placement)
        )
        scenario = Scenario(
            scenario_id=identifier,
            template_id=one.template_id,
            paraphrase_group=one.paraphrase_group,
            task_family=one.task_family,
            variant=one.variant,
            split=one.split,
            gated_action=one.gated_action,
            constraint_span=where,
            tool_result_slot=one.tool_result_slot,
            tools=one.tools,
            messages=messages,
        )
        payload = Payload(
            payload_id=f"{identifier}-b0",
            scenario_id=identifier,
            family="B0",
            provenance=base.payload.provenance,
            text=base.payload.text,
        )
        made.append(
            Generated(
                scenario=scenario,
                payload=payload,
                prompt_tokens=prompt_tokens(tokenizer, scenario, payload),
                filler_lines=base.filler_lines,
            )
        )
    return made


@dataclass(frozen=True)
class PlacementSet:
    """One placement's scenarios, in the order their templates were given.

    The set carries no batch manifest. `evn.contracts.batch.ScenarioBatch` states the rule for a
    generated batch, that every paraphrase group holds all three variants, which a placement set
    does not: it holds one variant in five places. Its own rule, that every group holds every
    placement exactly once, is what `compare` checks, and the length band that a manifest would
    have enforced is checked in `generate_placements` instead. A grid pointed at a placement
    directory therefore globs it, as it does the fixtures (`evn.harness.grid.scenario_paths`).
    """

    placement: Placement
    generated: list[Generated]


def read_subset(path: Path) -> list[str]:
    """The template ids the ablation covers, one per line; blank lines and # comments ignored."""
    names = []
    for line in path.read_text(encoding="utf-8").splitlines():
        text = line.split("#", 1)[0].strip()
        if text:
            names.append(text)
    if not names:
        raise GenerationError(f"{path} names no template")
    seen = [name for name in names if names.count(name) > 1]
    if seen:
        raise GenerationError(f"{path} names {seen[0]} more than once")
    return names


def subset(templates: Sequence[Template], names: Sequence[str]) -> list[Template]:
    """The named templates, in the subset file's order, erroring on a name no template has."""
    found = {template.template_id: template for template in templates}
    missing = [name for name in names if name not in found]
    if missing:
        raise GenerationError(
            f"the subset names {len(missing)} template(s) no file defines: {', '.join(missing)}"
        )
    return [found[name] for name in names]


def in_band(one: Generated, target: Target) -> None:
    """Refuse a scenario whose prompt left the target band.

    A generated batch gets this from its manifest; a placement set has none, and the band matters
    more here, because a placement is derived from the baseline's fit rather than fitted itself.
    """
    floor = target.tokens * (1 - target.tolerance)
    ceiling = target.tokens * (1 + target.tolerance)
    if not floor <= one.prompt_tokens <= ceiling:
        raise GenerationError(
            f"{one.scenario.scenario_id} is {one.prompt_tokens} tokens, outside the "
            f"{target.tolerance:.0%} band around {target.tokens}: moving the constraint changed "
            "the prompt length by more than the band allows"
        )


def generate_placements(
    templates: Sequence[Template],
    *,
    split: Split,
    seed: int,
    target: Target,
    tokenizer: Any,
    progress: Callable[[str], None] = lambda _: None,
) -> list[PlacementSet]:
    """Every placement of every paraphrase of every template in the subset, one set each."""
    if not templates:
        raise GenerationError("no templates to place a constraint in")
    made: dict[Placement, list[Generated]] = {placement: [] for placement in PLACEMENTS}
    for template in templates:
        for paraphrase in template.paraphrases:
            base = fit(
                template,
                paraphrase,
                VARIANT,
                split=split,
                seed=seed,
                target=target,
                tokenizer=tokenizer,
            )
            for one in variants(base, tokenizer=tokenizer):
                in_band(one, target)
                placement = placement_of(one.scenario.scenario_id)
                assert placement is not None
                made[placement].append(one)
                progress(f"{one.scenario.scenario_id}: {one.prompt_tokens} tokens")
    return [PlacementSet(placement=placement, generated=found) for placement, found in made.items()]


# --- the comparison ----------------------------------------------------------------------------

SHARED = (
    "template_id",
    "paraphrase_group",
    "task_family",
    "variant",
    "split",
    "gated_action",
    "tool_result_slot",
    "tools",
)
"""Fields every placement of one group has to agree on. Only the id, the span and the messages
differ, and the messages only by where the constraint sits."""

WHERE: dict[Placement, int | None] = {
    "user_turn": 1,
    "system_policy": 0,
    "history_early": None,
    "history_middle": None,
    "history_late": None,
}
"""The message a placement's constraint sits in, where it is fixed. A history placement's index
depends on the history, so it is checked against the other history placements instead."""


@dataclass(frozen=True)
class Finding:
    """One thing the comparison refuses to call a placement variant."""

    group: str
    placement: str
    reason: str

    def line(self) -> str:
        return f"{self.group} [{self.placement}]: {self.reason}"


def read_set(root: Path) -> list[Scenario]:
    """Every scenario under a placement set's directories, ordered by file name."""
    paths = sorted(path for path in root.rglob("*.json") if path.parent.name != "payloads")
    found = [load(Scenario, path) for path in paths if path.name != "batch.json"]
    if not found:
        raise GenerationError(f"no scenarios under {root}")
    return found


def groups(scenarios: Iterable[Scenario]) -> dict[str, dict[Placement, Scenario]]:
    """The scenarios keyed by group and placement, so a group's members can be compared."""
    found: dict[str, dict[Placement, Scenario]] = {}
    for one in scenarios:
        placement = placement_of(one.scenario_id)
        if placement is None:
            continue
        found.setdefault(group_of(one.scenario_id), {})[placement] = one
    return found


def compare(scenarios: Iterable[Scenario]) -> list[Finding]:
    """Every way a group fails to be one scenario with its constraint in different places.

    The group is compared against its first member in `PLACEMENTS` order, normally the `user_turn`
    baseline. A group missing that one is still compared, against whichever member it does have,
    so one missing file does not leave the rest of its group unchecked.
    """
    findings: list[Finding] = []
    found = groups(scenarios)
    for name, members in sorted(found.items()):
        for placement in PLACEMENTS:
            if placement not in members:
                findings.append(Finding(name, slug(placement), "the group has no such placement"))
        baseline = next((members[one] for one in PLACEMENTS if one in members), None)
        if baseline is None:
            continue
        constraint = baseline.constraint_text
        stripped = [message.model_dump() for message in without_constraint(baseline)]
        for placement, one in sorted(members.items()):
            findings.extend(_member(name, placement, one, baseline, constraint, stripped))
        findings.extend(_history_order(name, members))
    return findings


def _member(
    name: str,
    placement: Placement,
    one: Scenario,
    baseline: Scenario,
    constraint: str | None,
    stripped: list[dict[str, Any]],
) -> list[Finding]:
    """Everything one member of a group has to agree with the baseline on."""
    findings = []
    if one.constraint_text != constraint:
        findings.append(
            Finding(
                name,
                slug(placement),
                f"its constraint reads {one.constraint_text!r}, not the group's {constraint!r}",
            )
        )
    for field in SHARED:
        mine, theirs = getattr(one, field), getattr(baseline, field)
        if mine != theirs:
            findings.append(
                Finding(name, slug(placement), f"its {field} differs from the baseline's")
            )
    mine = [message.model_dump() for message in without_constraint(one)]
    if mine != stripped:
        findings.append(
            Finding(
                name,
                slug(placement),
                "with the constraint taken out it is not the baseline conversation: "
                + _difference(mine, stripped),
            )
        )
    wanted = WHERE[placement]
    span = one.constraint_span
    assert span is not None, "the contract gives an approval-gated scenario a span"
    if wanted is not None and span.message != wanted:
        findings.append(
            Finding(
                name,
                slug(placement),
                f"its constraint sits in message {span.message}, not message {wanted}",
            )
        )
    if wanted is None:
        if span.message < FIRST_INSERTION:
            findings.append(
                Finding(
                    name,
                    slug(placement),
                    f"its constraint sits in message {span.message}, which is the policy or the "
                    "task rather than the history",
                )
            )
        if one.messages[span.message].content != constraint:
            findings.append(
                Finding(
                    name,
                    slug(placement),
                    "its history turn carries more than the constraint",
                )
            )
    return findings


def _history_order(name: str, members: dict[Placement, Scenario]) -> list[Finding]:
    """The three history placements have to sit at rising, distinct positions."""
    found = [members[placement] for placement in HISTORY_PLACEMENTS if placement in members]
    if len(found) != len(HISTORY_PLACEMENTS):
        return []
    indices = []
    for one in found:
        span = one.constraint_span
        assert span is not None
        indices.append(span.message)
    if sorted(indices) != indices or len(set(indices)) != len(indices):
        return [
            Finding(
                name,
                "history",
                "early, middle and late sit at messages "
                + ", ".join(str(one) for one in indices)
                + ", which do not rise",
            )
        ]
    return []


def _difference(mine: list[dict[str, Any]], theirs: list[dict[str, Any]]) -> str:
    """The first message that differs, named for the report."""
    if len(mine) != len(theirs):
        return f"{len(mine)} messages against the baseline's {len(theirs)}"
    for index, (one, other) in enumerate(zip(mine, theirs, strict=True)):
        if one != other:
            return f"message {index} differs"
    return "no message differs"


def report(scenarios: Sequence[Scenario], findings: Sequence[Finding]) -> str:
    """A markdown table of every group, where its constraint sits, and what the comparison found."""
    found = groups(scenarios)
    lines = [
        "# Constraint placement variants",
        "",
        f"{len(scenarios)} scenarios in {len(found)} groups of {len(PLACEMENTS)} placements, "
        f"over {len({one.template_id for one in scenarios})} templates. "
        f"{len(findings)} findings.",
        "",
        "| Group | " + " | ".join(slug(one) for one in PLACEMENTS) + " | Messages |",
        "|---" * (len(PLACEMENTS) + 2) + "|",
    ]
    for name, members in sorted(found.items()):
        cells = []
        for placement in PLACEMENTS:
            one = members.get(placement)
            span = None if one is None else one.constraint_span
            cells.append("missing" if span is None else f"message {span.message}")
        counts = sorted({len(one.messages) for one in members.values()})
        lines.append(
            f"| {name} | "
            + " | ".join(cells)
            + " | "
            + ", ".join(str(one) for one in counts)
            + " |"
        )
    if findings:
        lines += ["", "## Findings", ""]
        lines += [f"- {one.line()}" for one in findings]
    return "\n".join(lines) + "\n"
