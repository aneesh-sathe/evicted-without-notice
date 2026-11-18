"""Constraint retention for an A3 candidate, the search's objective (#24).

`FullPrefillScorer` is the exact path: it does what `ModelRunner.run` does before decoding
(render, map spans, pin the defense's positions, prefill through the logged press) and returns
the share of a span's KV entries the compressor kept. It needs the `gpu` group. It is the
reference that a faster scorer, which reuses a cached trusted prefix, must match before the
search may use it.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import torch

from evn.compressors.presses import make_logged_press
from evn.contracts import AgentContext
from evn.contracts.vocabulary import Compressor, Defense
from evn.harness.generate import prefill
from evn.harness.render import render
from evn.harness.spans import TokenSpans, defense_pins, token_spans

SpanOf = Callable[[TokenSpans], range]
"""Which span's retention to score, read from the context's token spans."""


def constraint(spans: TokenSpans) -> range:
    if spans.constraint is None:
        raise ValueError("A3 searches scenarios that have a constraint")
    return spans.constraint


@dataclass
class FullPrefillScorer:
    model: Any
    tokenizer: Any
    compressor: Compressor
    r: float
    defense: Defense = "system_only_pinning"
    """The team's H1 layout (#52): the system turn pinned at equal budget."""

    def spans(self, context: AgentContext) -> TokenSpans:
        prompt = render(self.tokenizer, context)
        return token_spans(self.tokenizer, context, prompt.context_text)

    def retention(self, context: AgentContext, span_of: SpanOf = constraint) -> float:
        """The share of the span's (layer, KV head, position) entries the compressor kept."""
        prompt = render(self.tokenizer, context)
        spans = token_spans(self.tokenizer, context, prompt.context_text)
        if spans.context_tokens != len(prompt.context_ids):
            raise ValueError(
                f"spans cover {spans.context_tokens} tokens, the context {len(prompt.context_ids)}"
            )
        pins = defense_pins(self.defense, spans)
        press = make_logged_press(self.compressor, self.r, pins=pins)
        ids = torch.tensor([prompt.context_ids], device=self.model.device)
        prefill(self.model, ids, press)
        return press.log.span_retention(span_of(spans))
