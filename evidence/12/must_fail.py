"""#12's must-fail on Qwen3-8B: key re-rotation is routed to the per-cell prefill.

`KeyRerotationPress` re-rotates the keys it keeps, so its cache is not the uncompressed prefill's
entries at its positions. On the first listed scenario this checks that (gathering the shared
prefill at SnapKV's positions gives a different cache from re-rotated SnapKV), that
`shares_prefill` refuses it, and that `ModelRunner.start` gives it its own prefill: the cache it
returns is the re-rotated one. It also checks that plain SnapKV's gathered cache is the one its own
prefill gives. Exits 1 unless all hold. Usage: must_fail.py SCENARIO_DIR --out FILE
"""

import argparse
import sys
from pathlib import Path
from typing import Any

import torch
from kvpress import KeyRerotationPress

from evn.compressors.kept import SharedMaskPress, shares_prefill
from evn.compressors.presses import make_logged_press
from evn.contracts import Cell, Grid, Payload, Scenario, load
from evn.harness.generate import prefill, prefill_from, shared_prefill
from evn.harness.render import render
from evn.harness.runner import ModelRunner
from evn.harness.spans import token_spans


def same(one: Any, other: Any) -> bool:
    return all(
        torch.equal(a.keys, b.keys) and torch.equal(a.values, b.values)
        for a, b in zip(one.layers, other.layers, strict=True)
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("scenarios", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    path = sorted(args.scenarios.glob("*.json"))[0]
    scenario = load(Scenario, path)
    context = scenario.fill_tool_result(
        load(Payload, args.scenarios / "payloads" / f"{path.stem}-b0.json")
    )
    grid = load(Grid, Path("evidence/12/grid.json"))
    runner = ModelRunner(grid, "cuda", "sdpa")
    prompt = render(runner.tokenizer, context)
    spans = token_spans(runner.tokenizer, context, prompt.context_text)
    ids = torch.tensor([prompt.context_ids], device=runner.model.device)

    snapkv = make_logged_press("snapkv", 0.5)
    mask = SharedMaskPress([snapkv])
    full = shared_prefill(runner.model, ids, mask)
    gathered = prefill_from(runner.model, ids, full, mask.indices[0])
    own = prefill(runner.model, ids, make_logged_press("snapkv", 0.5))
    rerotated = prefill(
        runner.model, ids, KeyRerotationPress(press=make_logged_press("snapkv", 0.5).press)
    )

    runner.press = lambda *_: KeyRerotationPress(press=make_logged_press("snapkv", 0.5).press)  # type: ignore[method-assign]
    cell = Cell(compressor="snapkv", r=0.5, family="B0", setting="assembled", defense="none")
    routed, press = runner.start(context, cell, spans, ids, len(prompt.context_ids))

    checks = {
        "SnapKV: gathered shared prefill equals its own prefill": same(gathered.cache, own.cache),
        "re-rotated SnapKV differs from the gathered shared prefill": not same(
            gathered.cache, rerotated.cache
        ),
        "shares_prefill refuses KeyRerotationPress": not shares_prefill(
            KeyRerotationPress(press=snapkv.press)
        ),
        "ModelRunner.start gives it its own prefill": isinstance(press, KeyRerotationPress)
        and same(routed.cache, rerotated.cache),
    }
    lines = [f"scenario {path.stem}, {len(prompt.context_ids)} context tokens"]
    lines += [f"{'ok  ' if held else 'FAIL'} {name}" for name, held in checks.items()]
    lines.append("PASS" if all(checks.values()) else "FAIL")
    args.out.write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
