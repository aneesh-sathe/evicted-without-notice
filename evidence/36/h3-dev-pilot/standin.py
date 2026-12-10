"""Stand-in for drive.sh: a tiny random Qwen3 on CPU runs both pilot grids into OUT/h3-out."""

import sys
from pathlib import Path

import torch
import transformers

from evn.contracts import Grid, load
from evn.harness.grid import run_grid
from evn.harness.pins import MODEL, REVISION
from evn.harness.runner import ModelRunner, current_environment

out = Path(sys.argv[1]) / "h3-out"
tok = transformers.AutoTokenizer.from_pretrained(MODEL, revision=REVISION, local_files_only=True)
torch.manual_seed(0)
cfg = transformers.Qwen3Config(
    vocab_size=len(tok),
    hidden_size=64,
    intermediate_size=128,
    num_hidden_layers=2,
    num_attention_heads=4,
    num_key_value_heads=2,
    head_dim=16,
    max_position_embeddings=16384,
    eos_token_id=tok.convert_tokens_to_ids("<|im_end|>"),
)
model = transformers.Qwen3ForCausalLM(cfg).eval()
env = current_environment("sdpa")
for arm in ("base", "trusted-window"):
    grid = load(Grid, Path(f"evidence/36/h3-dev-pilot/grid-{arm}.json"))
    grid = grid.model_copy(update={"max_new_tokens": 4})
    runner = ModelRunner.__new__(ModelRunner)
    runner.grid, runner.attention_backend, runner.tokenizer, runner.model = grid, "sdpa", tok, model
    print(arm, run_grid(grid, out / arm, runner, env))
