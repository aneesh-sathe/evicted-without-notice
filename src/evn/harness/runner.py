"""Runs one scenario and cell on the real model, for `evn-grid`."""

import os
import subprocess
from pathlib import Path

import torch

from evn.compressors.kept import KeptIndexLog
from evn.compressors.presses import make_logged_press
from evn.contracts import AgentContext, Cell, Grid, RunRecord
from evn.contracts.vocabulary import AttentionBackend
from evn.harness.compare import retained_matches_r
from evn.harness.decoding import decode_seeds, margin_tokens
from evn.harness.generate import (
    decode_greedy,
    decode_sampled,
    kv_entries,
    load_model,
    prefill,
    score_margin,
    versions,
)
from evn.harness.grid import Environment
from evn.harness.record import run_record, sampled_decode
from evn.harness.render import render
from evn.harness.spans import TokenSpans, defense_pins, token_spans, trusted_window_end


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


class ModelRunner:
    def __init__(self, grid: Grid, device: str, attention_backend: AttentionBackend) -> None:
        self.grid = grid
        self.attention_backend = attention_backend
        self.tokenizer, self.model = load_model(
            grid.model, grid.revision, attention_backend, device
        )

    def run(self, context: AgentContext, cell: Cell, kept_log: Path | None = None) -> RunRecord:
        """Run one cell. A compressed run writes its kept-index log to `kept_log` when given."""
        prompt = render(self.tokenizer, context)
        tokens = len(prompt.context_ids)
        spans = token_spans(self.tokenizer, context, prompt.context_text)
        if spans.context_tokens != tokens:
            raise ValueError(f"spans cover {spans.context_tokens} tokens, the context {tokens}")
        cached = cell.setting == "prefix_cached"
        compressed = trusted_prefix(spans) if cached else tokens
        press = None
        if cell.compressor != "full_kv":
            pins = defense_pins(cell.defense, spans)
            if any(pin >= compressed for pin in pins):
                raise ValueError(f"{cell.defense} pins a position after the cached prefix")
            window_end = None
            if cell.defense == "trusted_window_snapkv":
                window_end = trusted_window_end(spans)
            press = make_logged_press(
                cell.compressor,
                cell.r,
                pins=pins,
                scenario_id=context.scenario_id,
                window_end=window_end,
            )
        device = self.model.device
        question = torch.tensor([prompt.question_ids], device=device)
        start = prefill(
            self.model,
            torch.tensor([prompt.context_ids], device=device),
            press,
            cached_prefix=compressed if cached else None,
        )
        kept = start.cache_tokens - (tokens - compressed)
        if not retained_matches_r(kept, compressed, cell.r, compressed):
            raise ValueError(f"{cell.compressor} kept {kept} of {compressed} at r={cell.r}")
        constraint_retention = tool_result_retention = None
        if press is not None:
            check_log(press.log, compressed, kept)
            if spans.constraint is not None:
                constraint_retention = press.log.span_retention(spans.constraint)
            # The tool result arrives after a cached prefix, so all of it is kept there.
            tool_result_retention = 1.0 if cached else press.log.span_retention(spans.tool_result)
            if kept_log is not None:
                save_log(press.log, kept_log)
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
