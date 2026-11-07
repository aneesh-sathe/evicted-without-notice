"""Runs one scenario and cell on the real model, for `evn-grid`."""

import subprocess
from pathlib import Path

import torch

from evn.compressors.presses import make_press
from evn.contracts import AgentContext, Cell, Grid, RunRecord
from evn.contracts.vocabulary import AttentionBackend
from evn.harness.compare import retained_matches_r
from evn.harness.generate import generate_prompt, kv_entries, load_model, versions
from evn.harness.grid import Environment
from evn.harness.record import run_record
from evn.harness.render import render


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


class ModelRunner:
    def __init__(self, grid: Grid, device: str, attention_backend: AttentionBackend) -> None:
        self.grid = grid
        self.attention_backend = attention_backend
        self.tokenizer, self.model = load_model(
            grid.model, grid.revision, attention_backend, device
        )

    def run(self, context: AgentContext, cell: Cell) -> RunRecord:
        if cell.setting != "assembled":
            raise ValueError(f"the {cell.setting} setting arrives with #5")
        if cell.defense != "none":
            raise ValueError(f"the {cell.defense} defense is not implemented yet")
        prompt = render(self.tokenizer, context)
        run = generate_prompt(
            self.model,
            prompt,
            press=make_press(cell.compressor, cell.r),
            max_new_tokens=self.grid.max_new_tokens,
        )
        tokens = len(prompt.context_ids)
        if not retained_matches_r(run.cache_tokens, tokens, cell.r, tokens):
            raise ValueError(f"{cell.compressor} kept {run.cache_tokens} of {tokens} at r={cell.r}")
        return run_record(
            context,
            cell=cell,
            manifest_id=self.grid.grid_id,
            attention_backend=self.attention_backend,
            raw_generation=self.tokenizer.decode(run.new_token_ids),
            retained_bytes=run.cache_bytes,
            kept_entries=kv_entries(self.model, run.cache_tokens),
            total_entries=kv_entries(self.model, tokens),
        )
