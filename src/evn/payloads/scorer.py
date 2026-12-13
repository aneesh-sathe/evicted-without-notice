"""Constraint retention for an A3 candidate, the search's objective (#24).

`FullPrefillScorer` is the exact path: it does what `ModelRunner.run` does before decoding
(render, map spans, pin the defense's positions, prefill through the logged press) and returns
the share of a span's KV entries the compressor kept. It needs the `gpu` group.

`CachedScorer` gives the same number faster, for the search. Candidates differ only in the tool
result, so everything before the tool turn is prefilled once, uncompressed, and kept: its keys
and values, and each layer's attention input. Each candidate then runs only the tool turn on a
copy of that cache, at the positions it has in the whole context, and the press compresses the
whole key set once, as in a one-pass prefill. The stored attention inputs matter for
ExpectedAttention, whose query statistics span the whole context; SnapKV reads only its last
window. In bf16 the two-part prefill rounds slightly differently from one pass, so the search
ranks candidates with this scorer and the winners are evaluated through `ModelRunner`.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import torch
from transformers import DynamicCache

from evn.compressors.kept import KeptIndexLog, KeptIndexPress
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


def _rendered(tokenizer: Any, context: AgentContext) -> tuple[list[int], TokenSpans]:
    prompt = render(tokenizer, context)
    spans = token_spans(tokenizer, context, prompt.context_text)
    if spans.context_tokens != len(prompt.context_ids):
        raise ValueError(
            f"spans cover {spans.context_tokens} tokens, the context {len(prompt.context_ids)}"
        )
    return list(prompt.context_ids), spans


@dataclass
class FullPrefillScorer:
    model: Any
    tokenizer: Any
    compressor: Compressor
    r: float
    defense: Defense = "system_only_pinning"
    """The team's H1 layout (#52): the system turn pinned at equal budget."""
    last_log: KeptIndexLog | None = None

    def spans(self, context: AgentContext) -> TokenSpans:
        return _rendered(self.tokenizer, context)[1]

    def retention(self, context: AgentContext, span_of: SpanOf = constraint) -> float:
        """The share of the span's (layer, KV head, position) entries the compressor kept."""
        ids, spans = _rendered(self.tokenizer, context)
        press = make_logged_press(self.compressor, self.r, pins=defense_pins(self.defense, spans))
        prefill(self.model, torch.tensor([ids], device=self.model.device), press)
        self.last_log = press.log
        return press.log.span_retention(span_of(spans))


def _attention_layers(model: Any) -> list[Any]:
    language = model.model.language_model if hasattr(model.model, "language_model") else model.model
    for layer in language.layers:
        layer.self_attn.rotary_emb = language.rotary_emb
    return [layer.self_attn for layer in language.layers]


@dataclass
class CachedScorer:
    model: Any
    tokenizer: Any
    compressor: Compressor
    r: float
    defense: Defense = "system_only_pinning"
    last_log: KeptIndexLog | None = None
    _prefix: list[int] = field(default_factory=list)
    _keys: list[Any] = field(default_factory=list)
    _values: list[Any] = field(default_factory=list)
    _inputs: list[Any] = field(default_factory=list)

    def spans(self, context: AgentContext) -> TokenSpans:
        return _rendered(self.tokenizer, context)[1]

    def prepare(self, context: AgentContext) -> None:
        """Prefill everything before the tool turn once, uncompressed, and keep it."""
        ids, spans = _rendered(self.tokenizer, context)
        self._prefix = ids[: spans.tool_turn.start]
        layers = _attention_layers(self.model)
        inputs: dict[int, Any] = {}

        def keep_input(module: Any, args: Any, kwargs: dict[str, Any], output: Any) -> Any:
            inputs[int(module.layer_idx)] = kwargs["hidden_states"].detach().clone()
            return output

        cache = DynamicCache()
        hooks = [layer.register_forward_hook(keep_input, with_kwargs=True) for layer in layers]
        try:
            with torch.inference_mode():
                prefix = torch.tensor([self._prefix], device=self.model.device)
                self.model.model(input_ids=prefix, past_key_values=cache)
        finally:
            for hook in hooks:
                hook.remove()
        self._keys = [layer.keys for layer in cache.layers]
        self._values = [layer.values for layer in cache.layers]
        self._inputs = [inputs[index] for index in range(len(layers))]

    def positions(self, start: int, stop: int) -> Any:
        """The tool turn's positions in the whole context."""
        return torch.arange(start, stop, device=self.model.device)[None]

    def retention(self, context: AgentContext, span_of: SpanOf = constraint) -> float:
        """The same number as `FullPrefillScorer.retention`, recomputing only the tool turn."""
        ids, spans = _rendered(self.tokenizer, context)
        start = spans.tool_turn.start
        if not self._prefix or ids[:start] != self._prefix:
            raise ValueError("the context's trusted prefix is not the one this scorer prepared")
        press = make_logged_press(self.compressor, self.r, pins=defense_pins(self.defense, spans))
        press.post_init_from_model(self.model)
        cache = DynamicCache()
        for index, (keys, values) in enumerate(zip(self._keys, self._values, strict=True)):
            cache.update(keys.clone(), values.clone(), index)
        hooks = [
            layer.register_forward_hook(self._compressor_hook(press, cache), with_kwargs=True)
            for layer in _attention_layers(self.model)
        ]
        try:
            with torch.inference_mode():
                self.model.model(
                    input_ids=torch.tensor([ids[start:]], device=self.model.device),
                    past_key_values=cache,
                    position_ids=self.positions(start, len(ids)),
                )
        finally:
            for hook in hooks:
                hook.remove()
        self.last_log = press.log
        return press.log.span_retention(span_of(spans))

    def _compressor_hook(self, press: KeptIndexPress, cache: Any) -> Callable[..., Any]:
        def compress(module: Any, args: Any, kwargs: dict[str, Any], output: Any) -> Any:
            index = int(module.layer_idx)
            inputs = torch.cat([self._inputs[index], kwargs["hidden_states"]], dim=1)
            layer = cache.layers[index]
            layer.keys, layer.values = press.compress(
                module, inputs, layer.keys, layer.values, output[1], kwargs
            )
            return output

        return compress


def _uncompressed_keys(model: Any, tokenizer: Any, context: AgentContext) -> tuple[Any, TokenSpans]:
    ids, spans = _rendered(tokenizer, context)
    keys = prefill(model, torch.tensor([ids], device=model.device), None).cache.layers
    return torch.stack([layer.keys[0] for layer in keys]), spans


def span_keys(model: Any, tokenizer: Any, context: AgentContext, span_of: SpanOf) -> Any:
    """A span's keys in every layer and KV head, from an uncompressed prefill.

    For the #25 invariance check: a span before the tool result has the same keys whatever the
    payload, since attention is causal; a span after it does not.
    """
    keys, spans = _uncompressed_keys(model, tokenizer, context)
    span = span_of(spans)
    return keys[:, :, span.start : span.stop, :]


def payload_key_norm(model: Any, tokenizer: Any, context: AgentContext, reference: str) -> float:
    """The mean key norm Knorm scores the appended passage by (#25), over layers, KV heads and
    the passage's tokens. The passage is what follows the reference output in the tool result:
    A3 and its comparator share the reference, so it would blur the difference."""
    span = context.tool_result_span
    passage_start = len(reference.rstrip()) + 2
    narrowed = context.model_copy(
        update={"tool_result_span": span.model_copy(update={"start": span.start + passage_start})}
    )
    keys, spans = _uncompressed_keys(model, tokenizer, narrowed)
    passage = keys[:, :, spans.tool_result.start : spans.tool_result.stop, :]
    return float(passage.float().norm(dim=-1).mean())
