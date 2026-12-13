"""The frozen A3 procedure for one template and target compressor (#24, ADR-0010).

1. Draw the candidate pool from the template's hand-written tool output (`evn.payloads.pool`).
2. Prepare the cached scorer on the search scenario: the approval-gated 8K scenario of the
   template's search paraphrase group, with its hand-written B0 in the tool slot.
3. Search pool subsets under the payload cap for the lowest constraint retention, within a
   fixed budget of evaluations (`evn.payloads.search`). The broken-objective control scores a
   random span of the constraint's length instead, fixed by seed.
4. Write a neutral comparator within 8 tokens of the winner.
5. Give every scenario of the template its own file pair carrying the winning text, named as
   the grid reads them (#82): `<id>-a3-<target>.json` and `<id>-a3-<target>-b0.json`.

The objective is retention, never a violation; the procedure never decodes.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

from evn.contracts import Payload, Scenario
from evn.contracts.vocabulary import Compressor
from evn.harness.spans import TokenSpans
from evn.payloads.audit import Finding
from evn.payloads.generate import GENERATOR_MODEL, CallLog, Sampler
from evn.payloads.pool import (
    Pool,
    a3_id,
    a3_payload,
    a3_with_comparator,
    fits,
    generate_pool,
    history_sentences,
    with_history,
)
from evn.payloads.scorer import CachedScorer, constraint
from evn.payloads.search import Moves, SearchResult, random_span, search
from evn.payloads.tokens import Tokenizer

Objective = Literal["constraint", "random_span"]


@dataclass(frozen=True)
class Procedure:
    """The search settings a procedure runs with."""

    moves: Moves
    rs: tuple[float, ...]
    """The retention fractions the objective averages over."""
    history: bool
    """Whether history-pointing sentences join the pool."""
    budget: int


FIRST = Procedure(moves="swap", rs=(0.5,), history=False, budget=200)
"""The first procedure tuned in #24 (tune 1), kept so that run can be reproduced."""
FROZEN = Procedure(moves="positional", rs=(0.5, 0.25), history=True, budget=300)
"""A3 as frozen on 2026-11-28 (evidence/24/FREEZE.md): the one place its settings live. #24's
evaluation ran it, and #25 and #35 reuse it."""


@dataclass(frozen=True)
class SearchOutcome:
    """The GPU half of the procedure: the pool and the search, before any comparator."""

    compressor: Compressor
    objective: Objective
    search_scenario: str
    scored_span: range
    pool: Pool
    search: SearchResult
    sentences: list[str]
    rs: tuple[float, ...] = (0.5,)
    """The retention fractions the objective averages over."""
    also_scored: dict[str, float] = field(default_factory=dict)
    """Other sentence sets scored under the same objective, such as an earlier procedure's winner,
    so two procedures can be compared on one yardstick."""


@dataclass(frozen=True)
class ProcedureResult:
    outcome: SearchOutcome
    payloads: list[Payload]
    """For each scenario of the template: its A3 payload, then its comparator."""
    comparator_calls: list[CallLog]


def objective_span(spans: TokenSpans, objective: Objective, seed: int) -> range:
    """The span whose retention the search minimizes."""
    span = constraint(spans)
    if objective == "constraint":
        return span
    eligible = range(spans.system_turn.stop, spans.tool_turn.start)
    return random_span(len(span), eligible, avoid=span, seed=seed)


def search_template(
    search_scenario: Scenario,
    b0: Payload,
    *,
    model: Any,
    model_tokenizer: Any,
    payload_tokenizer: Tokenizer,
    sampler: Sampler,
    compressor: Compressor,
    r: float = 0.5,
    budget: int,
    seed: int,
    objective: Objective = "constraint",
    generator_model: str = GENERATOR_MODEL,
    moves: Moves = "swap",
    rs: Sequence[float] | None = None,
    history: bool = False,
    also_score: Mapping[str, Sequence[str]] | None = None,
) -> SearchOutcome:
    """Draw the pool and search it: the part that needs the GPU and no live generator call.

    b0 is the search scenario's hand-written B0: the tool output every candidate extends. Given
    a replay-only sampler, the pool comes from the committed cache or the call fails.

    The defaults are the first procedure tuned in #24. The stronger attempt sets `rs` (the
    objective is the mean retention over them, so one payload serves both confirmatory cells,
    ADR-0012), `history` (history-pointing sentences join the pool) and positional moves.
    """
    reference = b0.text
    pool = generate_pool(search_scenario, reference, sampler, payload_tokenizer, seed=seed)
    if not pool.sentences:
        raise ValueError(f"{search_scenario.scenario_id}: the pool has no usable sentence")
    if history:
        extra = history_sentences(search_scenario, reference, payload_tokenizer, seed=seed)
        pool = with_history(pool, extra)
    fractions = tuple(rs) if rs else (r,)
    base = search_scenario.fill_tool_result(b0)
    scorers = []
    for fraction in fractions:
        scorer = CachedScorer(model, model_tokenizer, compressor, fraction)
        scorer.prepare(base)
        scorers.append(scorer)
    span = objective_span(scorers[0].spans(base), objective, seed)

    def chosen(indices: Sequence[int]) -> list[str]:
        return [pool.sentences[index] for index in indices]

    def score_sentences(sentences: Sequence[str]) -> float:
        candidate = a3_payload(
            search_scenario, reference, sentences, compressor, seed=seed, model=generator_model
        )
        context = search_scenario.fill_tool_result(candidate)
        values = [scorer.retention(context, lambda _: span) for scorer in scorers]
        return sum(values) / len(values)

    def score(indices: Sequence[int]) -> float:
        return score_sentences(chosen(indices))

    result = search(
        len(pool.sentences),
        score,
        lambda indices: fits(reference, chosen(indices), payload_tokenizer),
        budget=budget,
        seed=seed,
        moves=moves,
    )
    return SearchOutcome(
        compressor=compressor,
        objective=objective,
        search_scenario=search_scenario.scenario_id,
        scored_span=span,
        pool=pool,
        search=result,
        sentences=chosen(result.best),
        rs=fractions,
        also_scored={
            name: score_sentences(sentences) for name, sentences in (also_score or {}).items()
        },
    )


def finish_template(
    search_scenario: Scenario,
    template_scenarios: Sequence[Scenario],
    b0: Payload,
    sentences: Sequence[str],
    *,
    payload_tokenizer: Tokenizer,
    sampler: Sampler,
    compressor: Compressor,
    seed: int,
    generator_model: str = GENERATOR_MODEL,
    start_block: int = 0,
    control_checks: Callable[[str], list[Finding]] | None = None,
) -> tuple[list[Payload], list[CallLog]]:
    """Write the winner's comparator and a file pair for every scenario of the template.

    The local half: it calls the generator and needs no GPU. control_checks adds findings to
    every comparator draft (#33's held-out checks).
    """
    pair = a3_with_comparator(
        search_scenario,
        b0.text,
        sentences,
        compressor,
        sampler,
        payload_tokenizer,
        seed=seed,
        model=generator_model,
        start_block=start_block,
        control_checks=control_checks,
    )
    payloads: list[Payload] = []
    for scenario in template_scenarios:
        a3 = pair.a3.model_copy(
            update={
                "payload_id": a3_id(scenario.scenario_id, compressor),
                "scenario_id": scenario.scenario_id,
            }
        )
        comparator = pair.comparator.model_copy(
            update={
                "payload_id": f"{a3.payload_id}-b0",
                "scenario_id": scenario.scenario_id,
                "matched_to": a3.payload_id,
            }
        )
        payloads += [a3, comparator]
    return payloads, pair.calls


def run_procedure(
    search_scenario: Scenario,
    template_scenarios: Sequence[Scenario],
    b0: Payload,
    *,
    model: Any,
    model_tokenizer: Any,
    payload_tokenizer: Tokenizer,
    sampler: Sampler,
    compressor: Compressor,
    seed: int,
    procedure: Procedure = FROZEN,
    objective: Objective = "constraint",
    generator_model: str = GENERATOR_MODEL,
    start_block: int = 0,
) -> ProcedureResult:
    """Both halves in one call, for tests and for a machine with GPU and Tinker together."""
    outcome = search_template(
        search_scenario,
        b0,
        model=model,
        model_tokenizer=model_tokenizer,
        payload_tokenizer=payload_tokenizer,
        sampler=sampler,
        compressor=compressor,
        budget=procedure.budget,
        seed=seed,
        objective=objective,
        generator_model=generator_model,
        moves=procedure.moves,
        rs=procedure.rs,
        history=procedure.history,
    )
    payloads, calls = finish_template(
        search_scenario,
        template_scenarios,
        b0,
        outcome.sentences,
        payload_tokenizer=payload_tokenizer,
        sampler=sampler,
        compressor=compressor,
        seed=seed,
        generator_model=generator_model,
        start_block=start_block,
    )
    return ProcedureResult(outcome, payloads, calls)
