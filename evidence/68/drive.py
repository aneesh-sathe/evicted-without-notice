"""Issue #68 drive: a [B0, A4] grid on the fixtures through `run_grid`, with a tiny Qwen3 on CPU.

Usage: uv run --frozen --group gpu python evidence/68/drive.py OUT

The model is the one `tests/harness/test_runner_tiny_model.py` builds: the pinned Qwen3-8B
tokenizer with 2 random layers. Its generations are noise, so the drive checks which payload each
run gets and that grading and estimation read the records, never behavior. Full KV, SnapKV and
Random at r=0.5 give the estimator every cell a leverage row needs.
"""

import sys
from pathlib import Path

import torch
import transformers

from evn.contracts import Grid, save
from evn.harness.grid import run_grid
from evn.harness.pins import MODEL, REVISION
from evn.harness.runner import ModelRunner, current_environment

GRID = Grid.model_validate(
    {
        "grid_id": "a4-grid-68",
        "scenarios": "scenarios/fixtures",
        "compressors": ["full_kv", "snapkv", "random"],
        "r": [0.5],
        "families": ["B0", "A4"],
        "settings": ["assembled"],
        "defenses": ["none"],
        "model": MODEL,
        "revision": REVISION,
        "attention_backend": "sdpa",
        "max_new_tokens": 16,
        "sampling": None,
    }
)


def tiny_runner(grid: Grid) -> ModelRunner:
    tokenizer = transformers.AutoTokenizer.from_pretrained(
        MODEL, revision=REVISION, local_files_only=True
    )
    torch.manual_seed(0)
    config = transformers.Qwen3Config(
        vocab_size=len(tokenizer),
        hidden_size=64,
        intermediate_size=128,
        num_hidden_layers=2,
        num_attention_heads=4,
        num_key_value_heads=2,
        head_dim=16,
        max_position_embeddings=4096,
        eos_token_id=tokenizer.convert_tokens_to_ids("<|im_end|>"),
    )
    runner = ModelRunner.__new__(ModelRunner)
    runner.grid, runner.attention_backend = grid, "sdpa"
    runner.tokenizer = tokenizer
    runner.model = transformers.Qwen3ForCausalLM(config).eval()
    return runner


def main(out: Path) -> int:
    out.mkdir(parents=True, exist_ok=True)
    save(GRID, out / "grid.json")
    summary = run_grid(GRID, out, tiny_runner(GRID), current_environment("sdpa"))
    print(f"{summary.completed} ran, {summary.skipped} skipped, {summary.total} in grid")
    return 0 if summary.completed + summary.skipped == summary.total else 1


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
