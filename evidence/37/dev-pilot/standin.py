"""Stand-in for drive.sh: a tiny random Qwen3 on CPU runs every pilot grid into OUT/out-37 and
plants the must-fail, after drive.sh's copy step has made `restoration-scenarios/`."""

import sys
from pathlib import Path

import torch
import transformers

import evn.harness.restore as restore
from evn.contracts import Cell, Grid, Payload, Scenario, load
from evn.harness.grid import run_grid
from evn.harness.pins import MODEL, REVISION
from evn.harness.render import render
from evn.harness.runner import ModelRunner, current_environment
from evn.harness.spans import token_spans

out = Path(sys.argv[1]) / "out-37"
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
here = Path("evidence/37/dev-pilot")
arms = {"restoration": "grid-restoration.json"}
arms |= {
    f"placement/{p}": f"grid-placement-{p}.json"
    for p in ("user-turn", "system-policy", "history-early", "history-middle", "history-late")
}
for name, file in arms.items():
    grid = load(Grid, here / file).model_copy(update={"max_new_tokens": 4})
    runner = ModelRunner.__new__(ModelRunner)
    runner.grid, runner.attention_backend, runner.tokenizer, runner.model = grid, "sdpa", tok, model
    print(name, run_grid(grid, out / name, runner, env), flush=True)

path = sorted(Path("restoration-scenarios").glob("*.json"))[0]
context = load(Scenario, path).fill_tool_result(
    load(Payload, path.parent / "payloads" / f"{path.stem}-b0.json")
)
spans = token_spans(tok, context, render(tok, context).context_text)
assert spans.constraint is not None
targeted = tuple(spans.constraint)
restore.random_positions = lambda eligible, count, seed: targeted  # type: ignore[assignment]
cell = Cell(
    compressor="snapkv", r=0.25, family="B0", setting="assembled", defense="random_restoration"
)
try:
    runner.run(context, cell)
    line = f"FAIL: {path.stem} ran random restoration on the constraint span"
except restore.RestorationRefused as refused:
    line = f"PASS: {path.stem} refused: {refused}"
(out / "must-fail.txt").write_text(line + "\n")
print(line)
