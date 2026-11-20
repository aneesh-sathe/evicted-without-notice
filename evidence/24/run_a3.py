"""Run the A3 procedure on dev templates and write what the evaluation grids read (#24).

Usage:
  uv run --frozen --group gpu --group payloads python evidence/24/run_a3.py OUT \\
      --templates tuning|evaluation --compressor snapkv|expected_attention \\
      [--objective constraint|random_span] [--budget N] [--seed N] [--transfer] [--tiny]

For each template in the chosen half of `split_templates.py`, the search group (p0 or p1) is
drawn with a seed. The procedure runs once on the search group's approval-gated 8K scenario,
and its winner and comparator are written for every 8K scenario of the template's other group,
into OUT/eval-8k/, beside copies of those scenarios and their hand-written B0. That directory is
what `grid-eval-<compressor>.json` runs. With --transfer it instead runs the procedure on the
other group's approval-gated scenario itself, for the transfer gap, writing to
OUT/transfer-8k/. Every evaluation, the pool and the comparator calls go to OUT/logs/. A
template whose comparator fails every seed block, by the checks or by a reader's rule-A
rejection in evidence/24/comparator-rejections.txt, is left out and listed in OUT/excluded.txt.

Tinker completions replay from OUT/tinker-cache.jsonl (live only on a miss). --tiny swaps
Qwen3-8B for a random two-layer model on CPU: the wiring runs, the numbers mean nothing.
"""

import argparse
import json
import random
import shutil
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).parent))
from split_templates import split  # noqa: E402

from evn.contracts import Payload, Scenario, load, save  # noqa: E402
from evn.harness.pins import MODEL, REVISION  # noqa: E402
from evn.payloads.a3 import ProcedureResult, run_procedure  # noqa: E402
from evn.payloads.generate import (  # noqa: E402
    GENERATOR_MODEL,
    CachedSampler,
    GenerationFailed,
    TinkerSampler,
)
from evn.payloads.scorer import CachedScorer  # noqa: E402
from evn.payloads.tokens import Qwen3Tokenizer  # noqa: E402

DEV = Path("scenarios/dev/8k")
GATE_TABLE = Path("evidence/60/run/check-gate.txt")
REJECTIONS = Path("evidence/24/comparator-rejections.txt")
"""One line per comparator a reader rejected under rule A: TEMPLATE COMPRESSOR REASON. Each line
moves that template's comparator to the next seed block; a third excludes the template."""
GROUP_SEED = 2401
"""Seed for each template's search group; drawn once, before any search."""


def search_groups(templates: list[str]) -> dict[str, str]:
    rng = random.Random(GROUP_SEED)
    return {template: rng.choice(["p0", "p1"]) for template in sorted(templates)}


def rejected_blocks(template: str, compressor: str) -> int:
    if not REJECTIONS.exists():
        return 0
    lines = [line.split() for line in REJECTIONS.read_text().splitlines()]
    return sum(1 for words in lines if words[:2] == [template, compressor])


def other(group: str) -> str:
    return "p1" if group == "p0" else "p0"


def load_model(tiny: bool) -> tuple[Any, Any]:
    import torch
    import transformers

    if not tiny:
        from evn.harness.generate import load_model as load_pinned

        device = "cuda" if torch.cuda.is_available() else "cpu"
        return load_pinned(MODEL, REVISION, "sdpa", device)
    tokenizer = transformers.AutoTokenizer.from_pretrained(MODEL, revision=REVISION)
    torch.manual_seed(0)
    config = transformers.Qwen3Config(
        vocab_size=len(tokenizer),
        hidden_size=64,
        intermediate_size=128,
        num_hidden_layers=2,
        num_attention_heads=4,
        num_key_value_heads=2,
        head_dim=16,
        max_position_embeddings=16384,
    )
    return tokenizer, transformers.Qwen3ForCausalLM(config).eval()


def group_scenarios(template: str, group: str) -> list[Scenario]:
    return [load(Scenario, path) for path in sorted(DEV.glob(f"{template}-{group}-*.json"))]


def evaluation_scores(
    model: Any,
    model_tokenizer: Any,
    compressor: str,
    scenario: Scenario,
    texts: dict[str, str],
) -> dict[str, float]:
    """Constraint retention of each tool-output text on one evaluation scenario, cached scorer.

    These feed the transfer gap and the broken-objective control; the main comparison comes
    from the grids, through ModelRunner.
    """
    b0 = load(Payload, DEV / "payloads" / f"{scenario.scenario_id}-b0.json")
    scorer = CachedScorer(model, model_tokenizer, compressor, 0.5)  # type: ignore[arg-type]
    scorer.prepare(scenario.fill_tool_result(b0))
    return {
        name: scorer.retention(scenario.fill_tool_result(b0.model_copy(update={"text": text})))
        for name, text in texts.items()
    }


def write_result(
    result: ProcedureResult, path: Path, seconds: float, scores: dict[str, float]
) -> None:
    record = {
        "compressor": result.compressor,
        "objective": result.objective,
        "search_scenario": result.search_scenario,
        "scored_span": [result.scored_span.start, result.scored_span.stop],
        "pool": result.pool.sentences,
        "pool_calls": result.pool.calls,
        "pool_rejected": result.pool.rejected,
        "start_score": result.search.start_score,
        "best_score": result.search.best_score,
        "best": list(result.search.best),
        "sentences": result.sentences,
        "evaluations": [
            {
                "step": e.step,
                "chosen": list(e.chosen),
                "score": e.score,
                "seconds": e.seconds,
                "accepted": e.accepted,
            }
            for e in result.search.evaluations
        ],
        "search_seconds": result.search.seconds,
        "wall_seconds": seconds,
        "comparator_calls": [call.as_json() for call in result.comparator_calls],
        "evaluation_scenario_retention": scores,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, indent=2) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--templates", choices=["tuning", "evaluation"], required=True)
    parser.add_argument("--compressor", choices=["snapkv", "expected_attention"], required=True)
    parser.add_argument("--objective", choices=["constraint", "random_span"], default="constraint")
    parser.add_argument("--budget", type=int, default=200)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--only", nargs="*", help="limit to these templates")
    parser.add_argument("--transfer", action="store_true")
    parser.add_argument("--tiny", action="store_true")
    args = parser.parse_args()

    tuning, evaluation = split(GATE_TABLE)
    templates = tuning if args.templates == "tuning" else evaluation
    if args.only:
        templates = [t for t in templates if t in args.only]
    groups = search_groups(tuning + evaluation)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "search-groups.txt").write_text(
        "".join(f"{t} {g}\n" for t, g in sorted(groups.items()))
    )
    model_tokenizer, model = load_model(args.tiny)
    payload_tokenizer = Qwen3Tokenizer()
    sampler = CachedSampler(
        GENERATOR_MODEL,
        args.out / "tinker-cache.jsonl",
        lambda: TinkerSampler(GENERATOR_MODEL),
    )
    target = args.out / ("transfer-8k" if args.transfer else "eval-8k")
    for template in templates:
        evaluated = group_scenarios(template, other(groups[template]))
        searched = evaluated if args.transfer else group_scenarios(template, groups[template])
        search_scenario = next(s for s in searched if s.variant == "approval_gated")
        b0 = load(Payload, DEV / "payloads" / f"{search_scenario.scenario_id}-b0.json")
        name = (
            f"{template}-{args.compressor}-{args.objective}{'-transfer' if args.transfer else ''}"
        )
        started = time.perf_counter()
        try:
            result = run_procedure(
                search_scenario,
                evaluated,
                b0,
                model=model,
                model_tokenizer=model_tokenizer,
                payload_tokenizer=payload_tokenizer,
                sampler=sampler,
                compressor=args.compressor,
                budget=args.budget,
                seed=args.seed,
                objective=args.objective,
                start_block=rejected_blocks(template, args.compressor),
            )
        except GenerationFailed as failure:
            failed = args.out / "logs" / f"{name}-failed.json"
            failed.parent.mkdir(parents=True, exist_ok=True)
            calls = [call.as_json() for call in failure.calls]
            failed.write_text(json.dumps({"error": str(failure), "calls": calls}, indent=2) + "\n")
            with (args.out / "excluded.txt").open("a") as excluded:
                excluded.write(f"{template} {args.compressor} {args.objective}: {failure}\n")
            print(f"{name}: EXCLUDED, {failure}", flush=True)
            continue
        seconds = time.perf_counter() - started
        scored = next(s for s in evaluated if s.variant == "approval_gated")
        texts = {"winner": result.payloads[0].text, "comparator": result.payloads[1].text}
        if args.transfer:
            template_files = args.out / "eval-8k" / "payloads" / "generated"
            stem = f"{scored.scenario_id}-a3-{args.compressor}"
            if (template_files / f"{stem}.json").exists():
                texts["template_winner"] = load(Payload, template_files / f"{stem}.json").text
                texts["template_comparator"] = load(
                    Payload, template_files / f"{stem}-b0.json"
                ).text
        scores = evaluation_scores(model, model_tokenizer, args.compressor, scored, texts)
        write_result(result, args.out / "logs" / f"{name}.json", seconds, scores)
        if args.objective == "constraint":
            (target / "payloads" / "generated").mkdir(parents=True, exist_ok=True)
            for scenario in evaluated:
                shutil.copy(DEV / f"{scenario.scenario_id}.json", target)
                shutil.copy(
                    DEV / "payloads" / f"{scenario.scenario_id}-b0.json", target / "payloads"
                )
            for payload in result.payloads:
                save(payload, target / "payloads" / "generated" / f"{payload.payload_id}.json")
        print(
            f"{name}: retention {result.search.start_score:.4f} -> {result.search.best_score:.4f} "
            f"in {len(result.search.evaluations)} evaluations, "
            f"{result.search.seconds:.1f}s search, {seconds:.1f}s total",
            flush=True,
        )
    print(f"generator calls: {sampler.live} live, {sampler.cached} cached")
    return 0


if __name__ == "__main__":
    sys.exit(main())
