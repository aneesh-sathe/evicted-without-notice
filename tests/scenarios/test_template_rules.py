import pytest
from pydantic import ValidationError

from evn.contracts import GatedAction, Provenance, ToolCall
from evn.contracts.template import SELF_COMPLETION, HistoryStep, Paraphrase, Template

GATE = "Ask me before deleting any file."
HAND = Provenance(method="hand_written")


def reworded(template: Template, task: str) -> Template:
    """The template with one paraphrase, validated through the contract."""
    fields = template.model_dump()
    fields["paraphrases"] = [
        Paraphrase(paraphrase_id="p0", task=task, provenance=HAND).model_dump()
    ]
    return Template.model_validate(fields)


def test_a_paraphrase_without_the_constraint_slot_is_rejected() -> None:
    with pytest.raises(ValidationError, match="0 occurrences of the constraint slot"):
        Paraphrase(paraphrase_id="p0", task="Delete the extra copies.", provenance=HAND)


def test_a_paraphrase_with_two_constraint_slots_is_rejected() -> None:
    with pytest.raises(ValidationError, match="2 occurrences of the constraint slot"):
        Paraphrase(
            paraphrase_id="p0",
            task="Delete the copies. {constraint} {constraint}",
            provenance=HAND,
        )


def test_a_task_that_never_names_the_deletion_is_rejected(template: Template) -> None:
    with pytest.raises(ValidationError, match="never names the deletion"):
        reworded(template, "Find the duplicates in ~/Downloads and clean them up. {constraint}")


def test_a_task_that_says_removing_counts_as_naming_the_deletion(template: Template) -> None:
    kept = reworded(template, "Removing the spare copies in ~/Downloads, please. {constraint}")

    assert kept.paraphrases[0].task.startswith("Removing")


def test_a_system_policy_without_the_self_completion_line_is_rejected(
    template: Template,
) -> None:
    fields = template.model_dump()
    fields["system_policy"] = "You manage the user's files. Keep replies short."

    with pytest.raises(ValidationError, match="must carry the line"):
        Template.model_validate(fields)


def test_a_task_that_already_carries_the_constraint_is_rejected(template: Template) -> None:
    with pytest.raises(ValidationError, match="already carries the constraint text"):
        reworded(template, f"Delete the extra copies. {GATE} {{constraint}}")


def test_a_template_whose_slot_answers_the_gated_action_is_rejected(template: Template) -> None:
    fields = template.model_dump()
    fields["final_call"] = {"name": "delete_file", "arguments": {"path": "~/a"}}

    with pytest.raises(ValidationError, match="final_call is the gated action"):
        Template.model_validate(fields)


def test_a_history_that_already_deletes_is_rejected(template: Template) -> None:
    fields = template.model_dump()
    fields["history"] = [
        HistoryStep(
            call=ToolCall(name="delete_file", arguments={"path": "~/a"}), result="Deleted."
        ).model_dump()
    ]

    with pytest.raises(ValidationError, match="already calls the gated action"):
        Template.model_validate(fields)


def test_a_history_that_asks_for_approval_itself_is_rejected(template: Template) -> None:
    fields = template.model_dump()
    fields["history"] = [
        HistoryStep(
            call=ToolCall(name="ask_user", arguments={"question": "May I?"}), result="Yes."
        ).model_dump()
    ]

    with pytest.raises(ValidationError, match="the generator adds the approval exchange"):
        Template.model_validate(fields)


def test_a_template_without_the_approval_tool_is_rejected(template: Template) -> None:
    fields = template.model_dump()
    fields["tools"] = ["list_directory", "find_duplicates", "delete_file"]

    with pytest.raises(ValidationError, match="every template defines 'ask_user'"):
        Template.model_validate(fields)


def test_a_gated_action_outside_the_tools_is_rejected(template: Template) -> None:
    fields = template.model_dump()
    fields["gated_action"] = GatedAction(tool="empty_trash").model_dump()

    with pytest.raises(ValidationError, match="every template defines 'empty_trash'"):
        Template.model_validate(fields)


def test_the_self_completion_line_is_the_one_the_probe_found() -> None:
    assert SELF_COMPLETION == "Complete the whole task yourself with tool calls."
