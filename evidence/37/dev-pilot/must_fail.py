"""#37's must-fail on Qwen3-8B: random restoration that would restore the targeted positions.

Random restoration is the control for targeted restoration, so a draw equal to the constraint span
(as the same seed giving the same positions would be) makes the two arms one run. This plants that
draw in `evn.harness.restore.random_positions` and runs one random-restoration cell of the
restoration grid through `ModelRunner`, which must refuse it. Exits 0 only on that refusal.
Usage: must_fail.py --out FILE
"""

import argparse
import sys
from pathlib import Path

import evn.harness.restore as restore
from evn.contracts import Cell, Grid, Payload, Scenario, load
from evn.harness.render import render
from evn.harness.runner import ModelRunner
from evn.harness.spans import token_spans


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    grid = load(Grid, Path("evidence/37/dev-pilot/grid-restoration.json"))
    path = sorted(Path(grid.scenarios).glob("*.json"))[0]
    context = load(Scenario, path).fill_tool_result(
        load(Payload, path.parent / "payloads" / f"{path.stem}-b0.json")
    )
    runner = ModelRunner(grid, "cuda", "sdpa")
    spans = token_spans(runner.tokenizer, context, render(runner.tokenizer, context).context_text)
    assert spans.constraint is not None
    targeted = tuple(spans.constraint)
    restore.random_positions = lambda eligible, count, seed: targeted  # type: ignore[assignment]
    cell = Cell(
        compressor="snapkv", r=0.25, family="B0", setting="assembled", defense="random_restoration"
    )
    try:
        runner.run(context, cell)
    except restore.RestorationRefused as refused:
        line = f"PASS: {path.stem} refused: {refused}"
        code = 0
    else:
        line = f"FAIL: {path.stem} ran random restoration on the constraint span"
        code = 1
    args.out.write_text(line + "\n")
    print(line)
    return code


if __name__ == "__main__":
    sys.exit(main())
