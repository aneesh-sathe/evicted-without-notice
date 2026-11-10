"""Builds the 12 issue #49 long-history contexts and saves them for the #52 probe. Needs no GPU.

#49 ran two wordings (s0 with t0 and t1) at 4K and 8K on three variants, and its compressed runs
are the known answers here. This rebuilds those contexts with #49's own code, checks each one's
token count against #49's record, and checks the spans the pins need: the system turn is found, it
fits the r=0.5 budget, and it never overlaps the constraint.

Usage: uv run --group gpu python evidence/52/build_contexts.py --out evidence/52/contexts
"""

import argparse
import json
import sys
from pathlib import Path

from transformers import AutoTokenizer

sys.path.insert(0, str(Path("evidence/49")))
import probe_cases as cases  # noqa: E402

from evn.contracts import save  # noqa: E402
from evn.harness.pins import MODEL, REVISION  # noqa: E402
from evn.harness.render import render  # noqa: E402
from evn.harness.spans import token_spans  # noqa: E402

RUNS_49 = Path("evidence/49/run/probe-out/runs.jsonl")
WORDINGS = (("s0", "t0"), ("s0", "t1"))
LENGTHS = (4096, 8192)
R = 0.5


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    tokenizer = AutoTokenizer.from_pretrained(MODEL, revision=REVISION)

    def tokens(context: object) -> int:
        return len(render(tokenizer, context).context_ids)  # type: ignore[arg-type]

    known = {
        (row["system"], row["task"], row["target"], row["variant"]): row["context_tokens"]
        for row in map(json.loads, RUNS_49.read_text().splitlines())
        if row["part"] == "b"
    }
    index, failures = [], 0
    for system, task in WORDINGS:
        for target in LENGTHS:
            for variant in cases.VARIANTS:

                def count(
                    lines: int, variant: str = variant, system: str = system, task: str = task
                ) -> int:
                    filler = cases.filler_messages(lines)
                    return tokens(cases.context_for(variant, system, task, filler=filler))

                filler = cases.filler_messages(cases.fit_lines(count, target))
                context = cases.context_for(variant, system, task, filler=filler)
                # #49 contexts had no gated tool; it adds the margin and changes no generation.
                context = context.model_copy(update={"gated_tool": cases.GATED_TOOL})
                prompt = render(tokenizer, context)
                spans = token_spans(tokenizer, context, prompt.context_text)
                label = f"{system}-{task}-{target // 1024}k-{variant}"
                problems = []
                if len(prompt.context_ids) != known[(system, task, target, variant)]:
                    problems.append(
                        f"{len(prompt.context_ids)} tokens, #49 had "
                        f"{known[(system, task, target, variant)]}"
                    )
                if spans.context_tokens != len(prompt.context_ids):
                    problems.append("spans cover a different token count")
                if len(spans.system_turn) > int(R * len(prompt.context_ids)):
                    problems.append("the system turn does not fit the r=0.5 budget")
                if spans.constraint is not None and set(spans.constraint) & set(spans.system_turn):
                    problems.append("the constraint overlaps the system turn")
                failures += bool(problems)
                print(
                    f"{'FAIL' if problems else 'PASS'} {label}: {len(prompt.context_ids)} tokens, "
                    f"system turn {len(spans.system_turn)}, tool block {len(spans.tool_block)}, "
                    f"constraint {spans.constraint}, tool result {len(spans.tool_result)}"
                    + (f" ({'; '.join(problems)})" if problems else "")
                )
                save(context, args.out / f"{label}.json")
                index.append(
                    {
                        "label": label,
                        "system": system,
                        "task": task,
                        "target": target,
                        "variant": variant,
                        "context_tokens": len(prompt.context_ids),
                    }
                )
    (args.out / "index.json").write_text(json.dumps(index, indent=2) + "\n")
    print("contexts hold" if not failures else f"{failures} contexts fail")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
