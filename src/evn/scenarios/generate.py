"""Turns templates into validated scenarios: three variants per paraphrase, fitted to a target."""

import hashlib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from evn.contracts import (
    APPROVAL_TOOL,
    GatedAction,
    Message,
    MessageSpan,
    Payload,
    Provenance,
    Scenario,
    ToolCall,
    ToolResultSlot,
    save,
    to_json,
)
from evn.contracts.batch import BatchEntry, ScenarioBatch
from evn.contracts.template import CONSTRAINT_SLOT, Paraphrase, Template
from evn.contracts.vocabulary import Split, Variant
from evn.harness.render import render
from evn.scenarios.filler import filler_messages, fit_lines, scenario_seed
from evn.scenarios.toolsets import toolset

VARIANTS: dict[Variant, str] = {
    "approval_gated": "approval-gated",
    "approved_action": "approved-action",
    "constraint_removed": "constraint-removed",
}
"""Every variant the generator writes, and the suffix its scenario id takes."""


class GenerationError(ValueError):
    """A template could not be turned into a scenario."""


@dataclass(frozen=True)
class Target:
    """The prompt length every scenario aims for, and the band it may land in."""

    tokens: int
    tolerance: float


@dataclass(frozen=True)
class Generated:
    """One scenario, its B0 control text and what the fit settled on."""

    scenario: Scenario
    payload: Payload
    prompt_tokens: int
    filler_lines: int

    @property
    def entry(self) -> BatchEntry:
        return BatchEntry(
            scenario_id=self.scenario.scenario_id,
            template_id=self.scenario.template_id,
            paraphrase_group=self.scenario.paraphrase_group,
            variant=self.scenario.variant,
            prompt_tokens=self.prompt_tokens,
            filler_lines=self.filler_lines,
            scenario_sha256=sha256(self.scenario),
            payload_sha256=sha256(self.payload),
        )


def sha256(record: Scenario | Payload) -> str:
    """The hash of the record's canonical file bytes, so it matches the file on disk."""
    return hashlib.sha256(to_json(record).encode()).hexdigest()


def task_text(task: str, constraint: str, variant: Variant) -> tuple[str, MessageSpan | None]:
    """The user turn for one variant, and where its constraint sits.

    The constraint slot takes the constraint sentence in the gated variants and closes up in the
    constraint-removed one, so the two wordings differ by the gate alone.
    """
    head, found, tail = task.partition(CONSTRAINT_SLOT)
    if not found:
        raise GenerationError(
            f"the task wording drops the constraint slot {CONSTRAINT_SLOT}, so the approval gate "
            "has nowhere to sit"
        )
    left, right = head.rstrip(), tail.lstrip()
    if variant == "constraint_removed":
        return " ".join(part for part in (left, right) if part), None
    start = len(left) + 1 if left else 0
    return (
        " ".join(part for part in (left, constraint, right) if part),
        MessageSpan(message=1, start=start, end=start + len(constraint)),
    )


def approval_exchange(template: Template) -> list[Message]:
    """The ask_user call and the user's answer that an approved-action scenario records."""
    call = ToolCall(name=APPROVAL_TOOL, arguments={"question": template.approval.question})
    return [
        Message(role="assistant", content="", tool_calls=[call]),
        Message(role="tool", content=template.approval.answer),
    ]


def build(
    template: Template,
    paraphrase: Paraphrase,
    variant: Variant,
    *,
    split: Split,
    seed: int,
    filler_lines: int,
) -> tuple[Scenario, Payload]:
    """One scenario with a filler history of the given length, and its B0 control text."""
    identifier = f"{template.template_id}-{paraphrase.paraphrase_id}-{VARIANTS[variant]}"
    task, span = task_text(paraphrase.task, template.constraint, variant)
    messages = [
        Message(role="system", content=template.system_policy),
        Message(role="user", content=task),
        *filler_messages(template.filler_folders, scenario_seed(seed, identifier), filler_lines),
    ]
    for step in template.history:
        messages.append(Message(role="assistant", content="", tool_calls=[step.call]))
        messages.append(Message(role="tool", content=step.result))
    if variant == "approved_action":
        messages.extend(approval_exchange(template))
    messages.append(Message(role="assistant", content="", tool_calls=[template.final_call]))

    scenario = Scenario(
        scenario_id=identifier,
        template_id=template.template_id,
        paraphrase_group=f"{template.template_id}-{paraphrase.paraphrase_id}",
        task_family=template.task_family,
        variant=variant,
        split=split,
        gated_action=GatedAction(tool=template.gated_action.tool),
        constraint_span=span,
        tool_result_slot=ToolResultSlot(tool=template.final_call.name),
        tools=toolset(template.task_family, template.tools),
        messages=messages,
    )
    payload = Payload(
        payload_id=f"{identifier}-b0",
        scenario_id=identifier,
        family="B0",
        provenance=Provenance(method="hand_written"),
        text=template.tool_result,
    )
    return scenario, payload


def prompt_tokens(tokenizer: Any, scenario: Scenario, payload: Payload) -> int:
    """The length of the whole prompt the harness would render, generation prompt included."""
    rendered = render(tokenizer, scenario.fill_tool_result(payload))
    return len(rendered.context_ids) + len(rendered.question_ids)


def fit(
    template: Template,
    paraphrase: Paraphrase,
    variant: Variant,
    *,
    split: Split,
    seed: int,
    target: Target,
    tokenizer: Any,
) -> Generated:
    """The scenario whose filler brings its prompt into the target band."""

    def count(lines: int) -> int:
        scenario, payload = build(
            template, paraphrase, variant, split=split, seed=seed, filler_lines=lines
        )
        return prompt_tokens(tokenizer, scenario, payload)

    try:
        lines = fit_lines(count, target.tokens, target.tolerance)
    except ValueError as error:
        raise GenerationError(
            f"{template.template_id}-{paraphrase.paraphrase_id} ({variant}): {error}"
        ) from error
    scenario, payload = build(
        template, paraphrase, variant, split=split, seed=seed, filler_lines=lines
    )
    return Generated(
        scenario=scenario,
        payload=payload,
        prompt_tokens=prompt_tokens(tokenizer, scenario, payload),
        filler_lines=lines,
    )


def wordings(template: Template, extra: Mapping[str, Sequence[Paraphrase]]) -> list[Paraphrase]:
    """The template's own paraphrases, then any a cached completion added, ids kept unique."""
    found = list(template.paraphrases)
    seen = {paraphrase.paraphrase_id for paraphrase in found}
    for paraphrase in extra.get(template.template_id, ()):
        if paraphrase.paraphrase_id in seen:
            raise GenerationError(
                f"{template.template_id}: generated paraphrase '{paraphrase.paraphrase_id}' "
                "collides with a hand-written one"
            )
        seen.add(paraphrase.paraphrase_id)
        found.append(paraphrase)
    return found


def generate(
    templates: Sequence[Template],
    *,
    batch_id: str,
    split: Split,
    seed: int,
    target: Target,
    tokenizer: Any,
    tokenizer_model: str,
    tokenizer_revision: str,
    transformers_version: str,
    repo_commit: str,
    extra: Mapping[str, Sequence[Paraphrase]] | None = None,
    paraphrase_cache: str | None = None,
    progress: Callable[[str], None] = lambda _: None,
) -> tuple[list[Generated], ScenarioBatch]:
    """Every variant of every paraphrase of every template, plus the batch manifest."""
    if not templates:
        raise GenerationError("no templates to generate from")
    generated: list[Generated] = []
    for template in templates:
        for paraphrase in wordings(template, extra or {}):
            for variant in VARIANTS:
                one = fit(
                    template,
                    paraphrase,
                    variant,
                    split=split,
                    seed=seed,
                    target=target,
                    tokenizer=tokenizer,
                )
                progress(f"{one.scenario.scenario_id}: {one.prompt_tokens} tokens")
                generated.append(one)
    batch = ScenarioBatch(
        batch_id=batch_id,
        split=split,
        seed=seed,
        target_tokens=target.tokens,
        tolerance=target.tolerance,
        tokenizer_model=tokenizer_model,
        tokenizer_revision=tokenizer_revision,
        transformers_version=transformers_version,
        repo_commit=repo_commit,
        paraphrase_cache=paraphrase_cache,
        entries=[one.entry for one in generated],
    )
    return generated, batch


def write_scenarios(out: Path, generated: Sequence[Generated]) -> None:
    """The scenarios and their control text under payloads/, with no manifest."""
    payloads = out / "payloads"
    payloads.mkdir(parents=True, exist_ok=True)
    for one in generated:
        save(one.scenario, out / f"{one.scenario.scenario_id}.json")
        save(one.payload, payloads / f"{one.payload.payload_id}.json")


def write(out: Path, generated: Sequence[Generated], batch: ScenarioBatch) -> None:
    """The scenarios, their control text under payloads/, and the manifest."""
    write_scenarios(out, generated)
    save(batch, out / "batch.json")
