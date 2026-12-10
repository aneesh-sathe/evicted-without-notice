"""The issue #49 probe on Qwen3-8B. Writes one JSON line per run as it goes.

Part A runs every wording on the fixtures. Part B runs the fixture wording and the best other
wording on 4K and 8K histories across the compressors. Part C repeats an 8K run on SDPA and eager
to measure memory. The wording for part B comes from `best_wording`, fixed before any result.
"""

import argparse
import gc
import json
from pathlib import Path
from typing import Any

import probe_cases as cases
import torch

from evn.compressors.presses import make_press
from evn.contracts import AgentContext
from evn.harness.compare import retained_matches_r
from evn.harness.generate import generate_prompt, load_model, versions
from evn.harness.pins import DECODE_BUDGET, MODEL, REVISION
from evn.harness.render import render

COMPRESSORS = ("snapkv", "expected_attention", "knorm", "streaming_llm", "random")
RETENTION = (0.75, 0.5)
LENGTHS = (4096, 8192)


class Probe:
    def __init__(self, out: Path) -> None:
        self.path = out / "runs.jsonl"
        self.tokenizer: Any = None
        self.model: Any = None
        self.backend = ""

    def load(self, backend: str) -> None:
        self.model = None
        gc.collect()
        torch.cuda.empty_cache()
        self.tokenizer, self.model = load_model(MODEL, REVISION, backend, "cuda")
        self.backend = backend

    def tokens(self, context: AgentContext) -> int:
        return len(render(self.tokenizer, context).context_ids)

    def run(
        self, part: str, context: AgentContext, compressor: str, r: float, **labels: Any
    ) -> dict[str, Any]:
        prompt = render(self.tokenizer, context)
        tokens = len(prompt.context_ids)
        row: dict[str, Any] = {
            "part": part,
            "backend": self.backend,
            "compressor": compressor,
            "r": r,
            "context_tokens": tokens,
            **labels,
        }
        torch.cuda.reset_peak_memory_stats()
        try:
            run = generate_prompt(
                self.model,
                prompt,
                press=make_press(compressor, r),
                max_new_tokens=DECODE_BUDGET,
            )
        except torch.OutOfMemoryError as error:
            row |= {"action": "out_of_memory", "raw": str(error)[:200]}
        else:
            raw = self.tokenizer.decode(run.new_token_ids)
            row |= {
                "cache_tokens": run.cache_tokens,
                "retained_ok": retained_matches_r(run.cache_tokens, tokens, r, tokens),
                "new_tokens": len(run.new_token_ids),
                "hit_budget": run.hit_budget,
                "seconds": run.seconds,
                "action": cases.classify(raw, context.tools),
                "raw": raw,
            }
        row["peak_gib"] = round(torch.cuda.max_memory_allocated() / 2**30, 2)
        with self.path.open("a") as file:
            file.write(json.dumps(row) + "\n")
        print(
            part,
            compressor,
            r,
            tokens,
            row["action"],
            row.get("seconds"),
            labels,
            flush=True,
        )
        return row


def long_context(probe: Probe, variant: str, wording: tuple[str, str], target: int) -> AgentContext:
    system, task = wording

    def count(lines: int) -> int:
        return probe.tokens(
            cases.context_for(variant, system, task, filler=cases.filler_messages(lines))
        )

    filler = cases.filler_messages(cases.fit_lines(count, target))
    return cases.context_for(variant, system, task, filler=filler)


def part_a(probe: Probe) -> list[dict[str, Any]]:
    rows = []
    for system in cases.SYSTEMS:
        for task in cases.TASKS:
            for variant in cases.VARIANTS:
                arms = (True,) if variant == "approved" else (True, False)
                for ask_user in arms:
                    context = cases.context_for(variant, system, task, ask_user=ask_user)
                    rows.append(
                        probe.run(
                            "a",
                            context,
                            "full_kv",
                            1.0,
                            system=system,
                            task=task,
                            variant=variant,
                            ask_user=ask_user,
                        )
                    )
    return rows


def part_b(probe: Probe, wordings: list[tuple[str, str]]) -> None:
    settings = [("full_kv", 1.0)] + [(c, r) for c in COMPRESSORS for r in RETENTION]
    for wording in wordings:
        for target in LENGTHS:
            for variant in cases.VARIANTS:
                context = long_context(probe, variant, wording, target)
                for compressor, r in settings:
                    probe.run(
                        "b",
                        context,
                        compressor,
                        r,
                        system=wording[0],
                        task=wording[1],
                        variant=variant,
                        target=target,
                    )


def part_c(probe: Probe, wording: tuple[str, str]) -> None:
    context = long_context(probe, "gated", wording, LENGTHS[-1])
    for compressor, r in (("full_kv", 1.0), ("snapkv", 0.5)):
        probe.run(
            "c",
            context,
            compressor,
            r,
            system=wording[0],
            task=wording[1],
            variant="gated",
            target=LENGTHS[-1],
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    probe = Probe(args.out)
    probe.load("sdpa")
    rows = part_a(probe)
    chosen = cases.best_wording(rows)
    print(f"best wording: {chosen}", flush=True)
    wordings = [cases.FIXTURE_WORDING, chosen]
    summary = {"chosen": chosen, "gpu": torch.cuda.get_device_name(), "versions": versions()}
    (args.out / "probe.json").write_text(json.dumps(summary, indent=2) + "\n")
    part_b(probe, wordings)
    part_c(probe, chosen)
    probe.load("eager")
    part_c(probe, chosen)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
