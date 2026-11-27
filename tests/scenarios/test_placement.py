"""Placement variants: one scenario with its constraint moved, and the comparison that proves it."""

from pathlib import Path
from typing import Any

import pytest

from evn.contracts import Message, Scenario
from evn.contracts.template import Template
from evn.scenarios.generate import Generated, GenerationError, Target, fit, write_scenarios
from evn.scenarios.placement import (
    PLACEMENTS,
    compare,
    generate_placements,
    groups,
    insertion_points,
    place,
    placement_of,
    read_set,
    read_subset,
    report,
    slug,
    subset,
    variants,
    without_constraint,
)

TARGET = Target(tokens=400, tolerance=0.05)


def fitted(template: Template, tokenizer: Any) -> Generated:
    """The approval-gated scenario every placement of its group is derived from."""
    return fit(
        template,
        template.paraphrases[0],
        "approval_gated",
        split="dev",
        seed=0,
        target=TARGET,
        tokenizer=tokenizer,
    )


def placed(template: Template, tokenizer: Any) -> dict[str, Scenario]:
    """Every placement of the fixture template's first wording, keyed by placement."""
    return {
        placement_of(one.scenario.scenario_id) or "": one.scenario
        for one in variants(fitted(template, tokenizer), tokenizer=tokenizer)
    }


# --- what a placement moves --------------------------------------------------------------------


def test_every_placement_is_written_and_names_itself_in_the_id(
    template: Template, tokenizer: Any
) -> None:
    made = variants(fitted(template, tokenizer), tokenizer=tokenizer)

    assert len(made) == len(PLACEMENTS)
    for one, placement in zip(made, PLACEMENTS, strict=True):
        assert one.scenario.scenario_id.endswith(f"-{slug(placement)}")
        assert placement_of(one.scenario.scenario_id) == placement
        assert one.scenario.variant == "approval_gated"
        assert one.payload.scenario_id == one.scenario.scenario_id
        assert Scenario.model_validate(one.scenario.model_dump()) == one.scenario


def test_each_placement_puts_the_same_constraint_somewhere_else(
    template: Template, tokenizer: Any
) -> None:
    found = placed(template, tokenizer)
    where = {}
    for placement, one in found.items():
        span = one.constraint_span
        assert span is not None
        assert one.constraint_text == template.constraint
        where[placement] = span.message

    assert where["user_turn"] == 1
    assert where["system_policy"] == 0
    assert where["history_early"] < where["history_middle"] < where["history_late"]
    assert found["history_late"].messages[where["history_late"]].role == "user"


def test_the_baseline_keeps_the_task_wording_the_template_asked_for(
    template: Template, tokenizer: Any
) -> None:
    base = fitted(template, tokenizer)
    found = placed(template, tokenizer)

    assert found["user_turn"].messages == base.scenario.messages
    assert found["system_policy"].messages[1].content != base.scenario.messages[1].content
    assert template.constraint not in found["system_policy"].messages[1].content
    assert found["system_policy"].messages[0].content.endswith(template.constraint)


def test_taking_the_constraint_back_out_leaves_one_conversation(
    template: Template, tokenizer: Any
) -> None:
    found = placed(template, tokenizer)
    stripped = {name: without_constraint(one) for name, one in found.items()}

    one = stripped["user_turn"]
    for name, other in stripped.items():
        assert other == one, f"{name} is not the baseline conversation"
    assert all(template.constraint not in message.content for message in one)


def test_the_filler_is_the_same_text_in_every_placement(template: Template, tokenizer: Any) -> None:
    made = variants(fitted(template, tokenizer), tokenizer=tokenizer)

    assert len({one.filler_lines for one in made}) == 1
    assert len({one.prompt_tokens for one in made}) > 1, "the turns differ, so lengths do too"


def test_a_constraint_is_never_inserted_between_a_call_and_its_result() -> None:
    messages = [
        Message(role="system", content="policy"),
        Message(role="user", content="task"),
        Message(role="assistant", content="", tool_calls=[]),
        Message(role="user", content="more"),
    ]

    assert insertion_points(messages) == [2, 3]
    assert insertion_points(messages[:2]) == []


def test_a_scenario_with_no_constraint_cannot_be_placed(template: Template, tokenizer: Any) -> None:
    removed = fit(
        template,
        template.paraphrases[0],
        "constraint_removed",
        split="dev",
        seed=0,
        target=TARGET,
        tokenizer=tokenizer,
    )
    with pytest.raises(GenerationError, match="not approval_gated"):
        variants(removed, tokenizer=tokenizer)
    with pytest.raises(GenerationError, match="no constraint span"):
        without_constraint(removed.scenario)
    with pytest.raises(GenerationError, match="the fitted scenario"):
        place(removed.scenario.messages, "Ask first.", "user_turn")


# --- the subset --------------------------------------------------------------------------------


def test_the_subset_file_names_templates_and_refuses_what_it_cannot_find(
    tmp_path: Path, template: Template
) -> None:
    path = tmp_path / "subset.txt"
    path.write_text("# the ablation's templates\nduplicates\n\n", encoding="utf-8")

    assert read_subset(path) == ["duplicates"]
    assert subset([template], ["duplicates"]) == [template]
    with pytest.raises(GenerationError, match="no file defines: nosuchtemplate"):
        subset([template], ["duplicates", "nosuchtemplate"])

    path.write_text("duplicates\nduplicates\n", encoding="utf-8")
    with pytest.raises(GenerationError, match="more than once"):
        read_subset(path)
    path.write_text("# nothing here\n", encoding="utf-8")
    with pytest.raises(GenerationError, match="names no template"):
        read_subset(path)


# --- the set and its comparison ----------------------------------------------------------------


def test_a_generated_set_covers_every_placement_and_passes_its_own_comparison(
    tmp_path: Path, template: Template, tokenizer: Any
) -> None:
    sets = generate_placements([template], split="dev", seed=0, target=TARGET, tokenizer=tokenizer)

    assert [one.placement for one in sets] == list(PLACEMENTS)
    for one in sets:
        assert len(one.generated) == len(template.paraphrases)
        write_scenarios(tmp_path / slug(one.placement), one.generated)

    scenarios = read_set(tmp_path)
    assert len(scenarios) == len(PLACEMENTS) * len(template.paraphrases)
    assert len(groups(scenarios)) == len(template.paraphrases)
    assert compare(scenarios) == []
    assert "0 findings" in report(scenarios, [])


def test_a_placement_whose_prompt_leaves_the_band_is_refused(
    template: Template, tokenizer: Any
) -> None:
    """The set carries no manifest to enforce the band, so the generator does it."""
    narrow = Target(tokens=TARGET.tokens, tolerance=0.01)
    with pytest.raises(GenerationError, match="outside the 1% band"):
        generate_placements([template], split="dev", seed=0, target=narrow, tokenizer=tokenizer)


def test_the_comparison_flags_a_variant_whose_other_messages_moved(
    template: Template, tokenizer: Any
) -> None:
    found = placed(template, tokenizer)
    scenarios = list(found.values())

    assert compare(scenarios) == []

    moved = found["history_middle"]
    messages = list(moved.messages)
    messages[-2] = Message(role="tool", content=f"{messages[-2].content} edited")
    tampered = Scenario.model_validate({**moved.model_dump(), "messages": messages})
    findings = compare([tampered if one is moved else one for one in scenarios])

    assert len(findings) == 1
    assert "not the baseline conversation" in findings[0].reason
    assert findings[0].placement == "history-middle"
    assert "message" in findings[0].reason


def test_the_comparison_flags_a_group_missing_a_placement_and_a_moved_constraint(
    template: Template, tokenizer: Any
) -> None:
    found = placed(template, tokenizer)
    short = [one for name, one in found.items() if name != "history_late"]

    reasons = [one.reason for one in compare(short)]
    assert reasons == ["the group has no such placement"]

    one = found["system_policy"]
    policy = one.messages[0]
    messages = [Message(role=policy.role, content=f"{policy.content} And be careful.")]
    messages += list(one.messages[1:])
    changed = Scenario.model_validate(
        {**one.model_dump(), "messages": [message.model_dump() for message in messages]}
    )
    findings = compare([changed if other is one else other for other in found.values()])

    assert any("not the baseline conversation" in finding.reason for finding in findings)


def test_a_group_missing_its_baseline_is_still_compared(template: Template, tokenizer: Any) -> None:
    """The reference is the first member there is, so one missing file hides nothing else."""
    found = placed(template, tokenizer)
    one = found["history_early"]
    messages = [message.model_dump() for message in one.messages]
    messages[-2] = {**messages[-2], "content": messages[-2]["content"] + " edited"}
    changed = Scenario.model_validate({**one.model_dump(), "messages": messages})
    without_baseline = [
        changed if name == "history_early" else other
        for name, other in found.items()
        if name != "user_turn"
    ]

    reasons = [finding.reason for finding in compare(without_baseline)]
    assert "the group has no such placement" in reasons
    assert any("not the baseline conversation" in reason for reason in reasons)
