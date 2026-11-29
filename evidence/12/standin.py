"""Stand-in for evidence/12/drive.sh: tiny random Qwen3 on CPU, the fixtures, both paths."""

import sys
from pathlib import Path

import torch
import transformers

from evn.contracts import Grid, load
from evn.harness.grid import run_grid
from evn.harness.pins import MODEL, REVISION
from evn.harness.runner import ModelRunner, current_environment

out = Path(sys.argv[1])
grid = load(Grid, Path("evidence/12/grid.json")).model_copy(
    update={"scenarios": "scenarios/fixtures", "max_new_tokens": 8, "r": [0.9, 0.75]}
)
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
    max_position_embeddings=4096,
    eos_token_id=tok.convert_tokens_to_ids("<|im_end|>"),
)
model = transformers.Qwen3ForCausalLM(cfg).eval()
env = current_environment("sdpa")
for name, shared in (("shared", True), ("per-cell", False)):
    r = ModelRunner.__new__(ModelRunner)
    r.grid, r.attention_backend, r.tokenizer, r.model = grid, "sdpa", tok, model
    r.shared_prefill = shared
    print(name, run_grid(grid, out / name, r, env))
