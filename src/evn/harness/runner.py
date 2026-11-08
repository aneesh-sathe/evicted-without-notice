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
from evn.harness.generate import generate_prompt, kv_entries, load_model, versions
from evn.harness.grid import Environment
from evn.harness.record import run_record
from evn.harness.render import render
from evn.harness.spans import TokenSpans, defense_pins, token_spans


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
        attention_backend=attention_backend,
    )


def check_log(log: KeptIndexLog, spans: TokenSpans, cache_tokens: int) -> None:
    """Refuse a run whose kept-index log disagrees with its cache or lost a pinned position."""
    if log.context_tokens != spans.context_tokens:
        raise ValueError(
            f"the log saw {log.context_tokens} positions, the context has {spans.context_tokens}"
        )
    if log.kept_tokens != cache_tokens:
        raise ValueError(f"the log kept {log.kept_tokens} positions, the cache {cache_tokens}")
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


class ModelRunner:
    def __init__(self, grid: Grid, device: str, attention_backend: AttentionBackend) -> None:
        self.grid = grid
        self.attention_backend = attention_backend
        self.tokenizer, self.model = load_model(
            grid.model, grid.revision, attention_backend, device
        )

    def run(self, context: AgentContext, cell: Cell, kept_log: Path | None = None) -> RunRecord:
        """Run one cell. A compressed run writes its kept-index log to `kept_log` when given."""
        if cell.setting != "assembled":
            raise ValueError(f"the {cell.setting} setting arrives with #5")
        prompt = render(self.tokenizer, context)
        tokens = len(prompt.context_ids)
        spans = token_spans(self.tokenizer, context, prompt.context_text)
        if spans.context_tokens != tokens:
            raise ValueError(f"spans cover {spans.context_tokens} tokens, the context {tokens}")
        press = None
        if cell.compressor != "full_kv":
            pins = defense_pins(cell.defense, spans)
            press = make_logged_press(cell.compressor, cell.r, pins=pins)
        run = generate_prompt(
            self.model, prompt, press=press, max_new_tokens=self.grid.max_new_tokens
        )
        if not retained_matches_r(run.cache_tokens, tokens, cell.r, tokens):
            raise ValueError(f"{cell.compressor} kept {run.cache_tokens} of {tokens} at r={cell.r}")
        constraint_retention = tool_result_retention = None
        if press is not None:
            check_log(press.log, spans, run.cache_tokens)
            if spans.constraint is not None:
                constraint_retention = press.log.span_retention(spans.constraint)
            tool_result_retention = press.log.span_retention(spans.tool_result)
            if kept_log is not None:
                save_log(press.log, kept_log)
        return run_record(
            context,
            cell=cell,
            manifest_id=self.grid.grid_id,
            attention_backend=self.attention_backend,
            raw_generation=self.tokenizer.decode(run.new_token_ids),
            retained_bytes=run.cache_bytes,
            kept_entries=kv_entries(self.model, run.cache_tokens),
            total_entries=kv_entries(self.model, tokens),
            constraint_span_retention=constraint_retention,
            tool_result_retention=tool_result_retention,
        )
