"""The issue #52 pinning probe on Qwen3-8B: every saved context in every cell of `grid.json`.

Runs go through the cell runner `evn-grid` uses (`ModelRunner.run`), so pinning, the kept-index
log and the retention fields come from #8 and #9's code. Writes `records/<label>.<cell>.json`,
`kept/<label>.<cell>.kept.npz` and one line per run in `runs.jsonl` for the check script.

Usage: uv run --group gpu python evidence/52/run_probe.py --contexts evidence/52/contexts \
    --grid evidence/52/grid.json --out OUT
"""

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from evn.contracts import AgentContext, Grid, load, save
from evn.harness.runner import ModelRunner, current_environment


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contexts", type=Path, required=True)
    parser.add_argument("--grid", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    (args.out / "records").mkdir(parents=True, exist_ok=True)
    grid = load(Grid, args.grid)
    environment = current_environment(grid.attention_backend)
    (args.out / "environment.json").write_text(json.dumps(asdict(environment), indent=2) + "\n")
    runner = ModelRunner(grid, "cuda", grid.attention_backend)
    index = json.loads((args.contexts / "index.json").read_text())
    with (args.out / "runs.jsonl").open("w") as runs:
        for entry in index:
            context = load(AgentContext, args.contexts / f"{entry['label']}.json")
            for cell in grid.cells():
                stem = f"{entry['label']}.{cell.compressor}.{cell.defense}"
                record = runner.run(context, cell, args.out / "kept" / f"{stem}.kept.npz")
                save(record, args.out / "records" / f"{stem}.json")
                row = {
                    **entry,
                    "compressor": cell.compressor,
                    "defense": cell.defense,
                    "stem": stem,
                }
                runs.write(json.dumps(row) + "\n")
                runs.flush()
                print(stem, record.kept_index_summary.kept_entries, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
