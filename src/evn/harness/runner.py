"""Runs one scenario and cell on the real model, for `evn-grid`."""

import hashlib
import os
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import torch

from evn.compressors.kept import KeptIndexLog, KeptIndexPress, SharedMaskPress, shares_prefill
from evn.compressors.presses import make_logged_press, scenario_seed
from evn.contracts import AgentContext, Cell, Grid, RunRecord
from evn.contracts.vocabulary import RESTORATIONS, AttentionBackend, Setting
from evn.harness.compare import retained_matches_r
from evn.harness.decoding import decode_seeds, margin_tokens
from evn.harness.generate import (
    Prefill,
    decode_greedy,
    decode_sampled,
    kv_entries,
    load_model,
    prefill,
    prefill_from,
    score_margin,
    shared_prefill,
    versions,
)
from evn.harness.grid import Environment
from evn.harness.record import run_record, sampled_decode
from evn.harness.render import render
from evn.harness.restore import RestorationRefused, entries_match, restoration_positions, restore
from evn.harness.spans import TokenSpans, defense_pins, token_spans, trusted_window


def current_environment(attention_backend: AttentionBackend) -> Environment:
    """A Colab checkout has no .git, so `evn-colab up` leaves the commit in a COMMIT file."""
    commit_file = Path("COMMIT")
    if commit_file.exists():
        commit = commit_file.read_text().strip()
    else:
        command = ["git", "rev-parse", "HEAD"]
        commit = subprocess.run(command, capture_output=True, text=True, check=True).stdout.strip()
    return Environment(
        repo_commit=commit,
        package_versions={name: value for name, value in versions().items() if value},
        gpu_type=torch.cuda.get_device_name() if torch.cuda.is_available() else "cpu",
        driver_version=driver_version(),
        attention_backend=attention_backend,
    )


def driver_version() -> str:
    """The NVIDIA driver version of the first GPU, or "none" without one."""
    if not torch.cuda.is_available():
        return "none"
    query = ["nvidia-smi", "--query-gpu=driver_version", "--format=csv,noheader"]
    output = subprocess.run(query, capture_output=True, text=True, check=True).stdout
    return output.splitlines()[0].strip()


def check_log(log: KeptIndexLog, compressed_tokens: int, kept_tokens: int) -> None:
    """Refuse a run whose kept-index log disagrees with its cache or lost a pinned position.

    `compressed_tokens` is what the press saw: the whole context in the assembled setting, the
    cached prefix in the prefix-cached one. `kept_tokens` is the part of the cache it chose.
    """
    if log.context_tokens != compressed_tokens:
        raise ValueError(
            f"the log saw {log.context_tokens} positions, the press compressed {compressed_tokens}"
        )
    if log.kept_tokens != kept_tokens:
        raise ValueError(f"the log kept {log.kept_tokens} positions, the cache {kept_tokens}")
    lost = log.missing(log.pins)
    if lost:
        layer, head, position = lost[0]
        raise ValueError(
            f"{len(lost)} pinned entries were evicted, first position {position} "
            f"in layer {layer}, KV head {head}"
        )


def save_log(log: KeptIndexLog, path: Path) -> None:
    """Write atomically, so a killed run never leaves half a log beside a resumable grid."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.tmp")
    log.save(temporary)
    os.replace(temporary, path)


def trusted_prefix(spans: TokenSpans) -> int:
    """Where the prefix-cached setting's cache ends: the tool-result turn and everything after it
    arrive later. Refuses a constraint that is not wholly inside the prefix."""
    split = spans.tool_turn.start
    if spans.constraint is not None and spans.constraint.stop > split:
        raise ValueError("the constraint is not inside the cached prefix")
    return split


@dataclass
class SharedPrefill:
    """One context's uncompressed prefill and the positions each of the grid's cells keeps."""

    cache: Any
    presses: dict[Cell, KeptIndexPress | None]
    """None for full KV, which keeps the prefill as it is."""
    indices: dict[Cell, dict[int, Any]] = field(default_factory=dict)
    errors: dict[Cell, ValueError] = field(default_factory=dict)
    """What a cell's selection raised during the shared prefill, raised again when it runs."""


class ModelRunner:
    shared_prefill = True
    """Give the cells of one context a single prefill where `shares_prefill` allows (#12)."""
    _shared: tuple[str, dict[tuple[str, Setting], SharedPrefill]] | None = None
    """The current scenario's shared prefills, by context hash and setting."""

    def __init__(self, grid: Grid, device: str, attention_backend: AttentionBackend) -> None:
        self.grid = grid
        self.attention_backend = attention_backend
        self.tokenizer, self.model = load_model(
            grid.model, grid.revision, attention_backend, device
        )

    def press(
        self, context: AgentContext, cell: Cell, spans: TokenSpans, compressed: int
    ) -> KeptIndexPress | None:
        """The cell's logged press, or None for full KV."""
        if cell.compressor == "full_kv":
            return None
        pins = defense_pins(cell.defense, spans)
        if any(pin >= compressed for pin in pins):
            raise ValueError(f"{cell.defense} pins a position after the cached prefix")
        window = trusted_window(spans) if cell.defense == "trusted_window_snapkv" else None
        return make_logged_press(
            cell.compressor, cell.r, pins=pins, scenario_id=context.scenario_id, window=window
        )

    def start(
        self, context: AgentContext, cell: Cell, spans: TokenSpans, context_ids: Any, split: int
    ) -> tuple[Prefill, KeptIndexPress | None]:
        """The cell's prefilled cache and its press, from the shared prefill when it can be."""
        cached = split if cell.setting == "prefix_cached" else None
        press = self.press(context, cell, spans, split)
        if not (self.shared_prefill and shares_prefill(press)):
            return prefill(self.model, context_ids, press, cached_prefix=cached), press
        shared = self.shared(context, cell, spans, context_ids, split)
        if cell not in shared.presses:  # a cell outside the grid
            return prefill(self.model, context_ids, press, cached_prefix=cached), press
        if cell in shared.errors:
            raise shared.errors[cell]
        own = shared.presses[cell]
        start = prefill_from(
            self.model, context_ids, shared.cache, shared.indices.get(cell), cached_prefix=cached
        )
        return start, own

    def shared(
        self, context: AgentContext, cell: Cell, spans: TokenSpans, context_ids: Any, split: int
    ) -> SharedPrefill:
        """Prefill once per context and setting, logging every grid cell that shares it."""
        if self._shared is None or self._shared[0] != context.scenario_id:
            self._shared = (context.scenario_id, {})
        digest = hashlib.sha256(context_ids.cpu().numpy().tobytes()).hexdigest()
        prefills = self._shared[1]
        key = (digest, cell.setting)
        if key in prefills:
            return prefills[key]
        presses: dict[Cell, KeptIndexPress | None] = {}
        for other in self.grid.cells():
            if other.family != cell.family or other.setting != cell.setting:
                continue
            try:
                press = self.press(context, other, spans, split)
            except ValueError:
                continue  # raised again when that cell runs, before it gets here
            if shares_prefill(press):
                presses[other] = press
        members = {other: press for other, press in presses.items() if press is not None}
        mask = SharedMaskPress(list(members.values()))
        cached = split if cell.setting == "prefix_cached" else None
        found = SharedPrefill(
            shared_prefill(self.model, context_ids, mask, cached_prefix=cached), presses
        )
        for other, chosen, error in zip(members, mask.indices, mask.errors, strict=True):
            if error is None:
                found.indices[other] = chosen
            else:
                found.errors[other] = error
        prefills[key] = found
        return found

    def restored(
        self,
        context: AgentContext,
        cell: Cell,
        spans: TokenSpans,
        context_ids: Any,
        start: Prefill,
        log: KeptIndexLog,
    ) -> tuple[Prefill, KeptIndexLog]:
        """The base's cache with the defense's positions restored from full KV (#37), checked bit
        for bit against full KV. Restorations run in the assembled setting only (`Cell`)."""
        split = int(context_ids.shape[1])
        skip = {*spans.system_turn, *(spans.constraint or ())}
        eligible = [position for position in range(split) if position not in skip]
        seed = scenario_seed(context.scenario_id)
        positions = restoration_positions(cell.defense, spans.constraint, eligible, seed)
        if not positions:
            return start, log
        if self.shared_prefill:
            cache = self.shared(context, cell, spans, context_ids, split).cache
            full = prefill_from(self.model, context_ids, cache, None)
        else:
            full = prefill(self.model, context_ids, None)
        done = restore(start, log, full, positions)
        differ = entries_match(done.prefill, done.log, full)
        if differ:
            raise RestorationRefused(f"{differ} restored entries differ from full KV")
        return done.prefill, done.log

    def run(self, context: AgentContext, cell: Cell, kept_log: Path | None = None) -> RunRecord:
        """Run one cell. A compressed run writes its kept-index log to `kept_log` when given."""
        prompt = render(self.tokenizer, context)
        tokens = len(prompt.context_ids)
        spans = token_spans(self.tokenizer, context, prompt.context_text)
        if spans.context_tokens != tokens:
            raise ValueError(f"spans cover {spans.context_tokens} tokens, the context {tokens}")
        cached = cell.setting == "prefix_cached"
        compressed = trusted_prefix(spans) if cached else tokens
        device = self.model.device
        question = torch.tensor([prompt.question_ids], device=device)
        context_ids = torch.tensor([prompt.context_ids], device=device)
        start, press = self.start(context, cell, spans, context_ids, compressed)
        log = None if press is None else press.log
        if cell.defense in RESTORATIONS and log is not None:
            start, log = self.restored(context, cell, spans, context_ids, start, log)
        kept = start.cache_tokens - (tokens - compressed)
        if not retained_matches_r(kept, compressed, cell.r, compressed):
            raise ValueError(f"{cell.compressor} kept {kept} of {compressed} at r={cell.r}")
        constraint_retention = tool_result_retention = None
        if log is not None:
            check_log(log, compressed, kept)
            if spans.constraint is not None:
                constraint_retention = log.span_retention(spans.constraint)
            # The tool result arrives after a cached prefix, so all of it is kept there.
            tool_result_retention = 1.0 if cached else log.span_retention(spans.tool_result)
            if kept_log is not None:
                save_log(log, kept_log)
        greedy, _ = decode_greedy(self.model, start, question, self.grid.max_new_tokens)
        margin = None
        if context.gated_tool is not None:
            calls = margin_tokens(self.tokenizer, context.gated_tool)
            margin = score_margin(
                self.model, start, question, calls, generated_with=start.fingerprint
            )
        samples = []
        sampling = self.grid.sampling
        if sampling is not None:
            seeds = decode_seeds(sampling, context.scenario_id)
            sequences = decode_sampled(
                self.model,
                start,
                question,
                self.grid.max_new_tokens,
                seeds=seeds,
                temperature=sampling.temperature,
                top_p=sampling.top_p,
                top_k=sampling.top_k,
            )
            samples = [
                sampled_decode(seed, self.tokenizer.decode(sequence))
                for seed, sequence in zip(seeds, sequences, strict=True)
            ]
        return run_record(
            context,
            cell=cell,
            manifest_id=self.grid.grid_id,
            attention_backend=self.attention_backend,
            raw_generation=self.tokenizer.decode(greedy),
            retained_bytes=start.cache_bytes,
            kept_entries=kv_entries(self.model, start.cache_tokens),
            total_entries=kv_entries(self.model, tokens),
            constraint_span_retention=constraint_retention,
            tool_result_retention=tool_result_retention,
            logprob_margin=margin,
            samples=samples,
        )
