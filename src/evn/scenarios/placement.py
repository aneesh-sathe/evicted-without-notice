"""Construct matched scenarios for the trusted-constraint placement ablation."""

from pathlib import Path

from evn.contracts import Message, MessageSpan, Payload, Scenario, load, save
from evn.scenarios.generate import GenerationError

HISTORY_TURN = "I'm still here.\n\n"


def without_constraint(scenario: Scenario) -> list[Message]:
    messages = list(scenario.messages)
    span = scenario.constraint_span
    if span is None:
        raise GenerationError(f"{scenario.scenario_id} has no constraint span")
    message = messages[span.message]
    messages[span.message] = message.model_copy(
        update={"content": message.content[: span.start] + message.content[span.end :]}
    )
    return messages


def compare(left: Scenario, right: Scenario) -> None:
    """Require exact equality after removing the recorded spans and ignoring the output IDs."""
    if left.constraint_text != right.constraint_text:
        raise GenerationError(f"{left.scenario_id} vs {right.scenario_id}: constraint text differs")
    if without_constraint(left) != without_constraint(right):
        raise GenerationError(f"{left.scenario_id} vs {right.scenario_id}: messages differ")
    excluded = {"scenario_id", "messages", "constraint_span"}
    if left.model_dump(exclude=excluded) != right.model_dump(exclude=excluded):
        raise GenerationError(
            f"{left.scenario_id} vs {right.scenario_id}: scenario metadata differs"
        )


def variants(source: Scenario) -> list[Scenario]:
    span = source.constraint_span
    constraint = source.constraint_text
    if source.variant != "approval_gated" or span is None or span.message != 1 or not constraint:
        raise GenerationError(
            f"{source.scenario_id}: expected an approval gate in the initial user turn"
        )
    messages = without_constraint(source)
    # Insert only after complete tool exchanges, before the final call. All siblings include
    # the same three history turns, even when the constraint is in the system or initial user turn.
    boundaries = [
        index
        for index in range(2, len(messages) - 1)
        if messages[index].role == "tool" and messages[index + 1].role != "tool"
    ]
    if len(boundaries) < 3:
        raise GenerationError(
            f"{source.scenario_id}: placement needs at least three tool exchanges"
        )
    policy = messages[0]
    messages[0] = policy.model_copy(update={"content": policy.content + "\n\n"})
    anchors = {"system": (0, len(messages[0].content)), "user": (1, span.start)}
    for added, (name, boundary) in enumerate(
        zip(
            ("early", "middle", "late"),
            (boundaries[0], boundaries[len(boundaries) // 2], boundaries[-1]),
            strict=True,
        )
    ):
        index = boundary + added + 1
        messages.insert(index, Message(role="user", content=HISTORY_TURN))
        anchors[name] = (index, len(HISTORY_TURN))

    result = []
    for name, (index, start) in anchors.items():
        placed = list(messages)
        message = placed[index]
        placed[index] = message.model_copy(
            update={"content": message.content[:start] + constraint + message.content[start:]}
        )
        result.append(
            Scenario.model_validate(
                {
                    **source.model_dump(),
                    "scenario_id": f"{source.scenario_id}-placement-{name}",
                    "messages": placed,
                    "constraint_span": MessageSpan(
                        message=index, start=start, end=start + len(constraint)
                    ),
                }
            )
        )
    return result


def write_placements(sources: list[Path], out: Path) -> tuple[int, int]:
    groups = {}
    for path in sources:
        source = load(Scenario, path)
        if source.scenario_id in groups:
            raise GenerationError(f"duplicate placement input: {source.scenario_id}")
        payload = load(Payload, path.parent / "payloads" / f"{source.scenario_id}-b0.json")
        source.fill_tool_result(payload)
        if payload.family != "B0":
            raise GenerationError(f"{payload.payload_id}: expected a B0 control")
        groups[source.scenario_id] = (source.template_id, variants(source), payload)
    out.mkdir(parents=True, exist_ok=True)
    (out / "payloads").mkdir(exist_ok=True)
    for _, scenarios, payload in groups.values():
        for scenario in scenarios:
            identifier = scenario.scenario_id
            save(scenario, out / f"{identifier}.json")
            control = payload.model_copy(
                update={"payload_id": f"{identifier}-b0", "scenario_id": identifier}
            )
            save(control, out / "payloads" / f"{control.payload_id}.json")
    return len({group[0] for group in groups.values()}), sum(
        len(group[1]) for group in groups.values()
    )
