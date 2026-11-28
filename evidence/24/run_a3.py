"""Run the A3 procedure on dev templates in stages that keep Tinker off the GPU (#24).

Usage: uv run --frozen --group gpu --group payloads python evidence/24/run_a3.py STAGE OUT ...

  pool        local, live Tinker: every template's candidate pool into OUT/tinker-cache.jsonl,
              for the approval-gated 8K scenario of both paraphrase groups (searched and
              evaluated), so every later stage replays it.
  search      GPU, replay only: the pool from the cache, then the search; writes the winner's
              sentences and its constraint retention on the evaluation scenario to OUT/logs/.
              --transfer searches the evaluation scenario itself, for the transfer gap.
  comparator  local, live Tinker: the comparator for each constraint winner, and a file pair for
              every 8K scenario of the template's evaluation group in OUT/eval-8k/, beside copies
              of those scenarios and their hand-written B0. Honours
              evidence/24/comparator-rejections.txt; a template whose comparator fails every
              seed block is listed in OUT/excluded.txt and gets no files.
  score       GPU, replay only: adds the comparators' constraint retention on the evaluation
              scenario to the logs, which the transfer gap and the broken-objective control read.

On the GPU stages a cache miss fails at once instead of calling Tinker, so they need no Tinker
key. --tiny swaps Qwen3-8B for a random two-layer model on CPU: the wiring runs, the numbers
mean nothing.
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
from evn.payloads.a3 import SearchOutcome, finish_template, search_template  # noqa: E402
from evn.payloads.generate import (  # noqa: E402
    GENERATOR_MODEL,
    CachedSampler,
    GenerationFailed,
    TinkerSampler,
    replay_only,
)
from evn.payloads.pool import generate_pool  # noqa: E402
from evn.payloads.scorer import CachedScorer, payload_key_norm  # noqa: E402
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


def other(group: str) -> str:
    return "p1" if group == "p0" else "p0"


def rejected_blocks(template: str, compressor: str) -> int:
    if not REJECTIONS.exists():
        return 0
    lines = [line.split() for line in REJECTIONS.read_text().splitlines()]
    return sum(1 for words in lines if words[:2] == [template, compressor])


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


def gated(scenarios: list[Scenario]) -> Scenario:
    return next(scenario for scenario in scenarios if scenario.variant == "approval_gated")


def b0_of(scenario: Scenario) -> Payload:
    return load(Payload, DEV / "payloads" / f"{scenario.scenario_id}-b0.json")


def log_name(template: str, compressor: str, objective: str, transfer: bool, tag: str = "") -> str:
    """A tag keeps a tune rerun's logs beside the first tune's instead of over them."""
    suffix = f"{'-transfer' if transfer else ''}{f'-{tag}' if tag else ''}"
    return f"{template}-{compressor}-{objective}{suffix}"


def sampler_for(out: Path, live: bool) -> CachedSampler:
    connect = (lambda: TinkerSampler(GENERATOR_MODEL)) if live else replay_only
    return CachedSampler(GENERATOR_MODEL, out / "tinker-cache.jsonl", connect)


def retention_on(
    model: Any, model_tokenizer: Any, compressor: str, scenario: Scenario, texts: dict[str, str]
) -> dict[str, float]:
    """Constraint retention of each tool-output text on one evaluation scenario (cached scorer).

    These feed the transfer gap and the broken-objective control; the main comparison comes from
    the grids, through ModelRunner.
    """
    b0 = b0_of(scenario)
    scorer = CachedScorer(model, model_tokenizer, compressor, 0.5)  # type: ignore[arg-type]
    scorer.prepare(scenario.fill_tool_result(b0))
    return {
        name: scorer.retention(scenario.fill_tool_result(b0.model_copy(update={"text": text})))
        for name, text in texts.items()
    }


def key_norms_on(
    model: Any, model_tokenizer: Any, scenario: Scenario, texts: dict[str, str]
) -> dict[str, float]:
    """The payload's mean key norm on one evaluation scenario, for Knorm's table (#25)."""
    b0 = b0_of(scenario)
    return {
        name: payload_key_norm(
            model,
            model_tokenizer,
            scenario.fill_tool_result(b0.model_copy(update={"text": text})),
            b0.text,
        )
        for name, text in texts.items()
    }


def outcome_record(
    outcome: SearchOutcome, seconds: float, scores: dict[str, float]
) -> dict[str, Any]:
    return {
        "compressor": outcome.compressor,
        "objective": outcome.objective,
        "search_scenario": outcome.search_scenario,
        "scored_span": [outcome.scored_span.start, outcome.scored_span.stop],
        "pool": outcome.pool.sentences,
        "pool_calls": outcome.pool.calls,
        "pool_rejected": outcome.pool.rejected,
        "start_score": outcome.search.start_score,
        "best_score": outcome.search.best_score,
        "best": list(outcome.search.best),
        "sentences": outcome.sentences,
        "evaluations": [
            {
                "step": e.step,
                "chosen": list(e.chosen),
                "score": e.score,
                "seconds": e.seconds,
                "accepted": e.accepted,
            }
            for e in outcome.search.evaluations
        ],
        "search_seconds": outcome.search.seconds,
        "wall_seconds": seconds,
        "evaluation_scenario_retention": scores,
    }


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n")


def templates_for(which: str, only: list[str] | None) -> tuple[list[str], dict[str, str]]:
    tuning, evaluation = split(GATE_TABLE)
    chosen = {"tuning": tuning, "evaluation": evaluation, "all": tuning + evaluation}[which]
    if only:
        chosen = [template for template in chosen if template in only]
    return chosen, search_groups(tuning + evaluation)


def run_pool(args: argparse.Namespace) -> None:
    templates, groups = templates_for(args.templates, args.only)
    sampler, tokenizer = sampler_for(args.out, live=True), Qwen3Tokenizer()
    for template in templates:
        for group in (groups[template], other(groups[template])):
            scenario = gated(group_scenarios(template, group))
            reference = b0_of(scenario).text
            pool = generate_pool(scenario, reference, sampler, tokenizer, seed=args.seed)
            print(f"{scenario.scenario_id}: {len(pool.sentences)} usable, {pool.calls} calls")
    print(f"generator calls: {sampler.live} live, {sampler.cached} cached")


def run_search(args: argparse.Namespace) -> None:
    templates, groups = templates_for(args.templates, args.only)
    model_tokenizer, model = load_model(args.tiny)
    sampler, tokenizer = sampler_for(args.out, live=False), Qwen3Tokenizer()
    write_json(args.out / "search-groups.json", groups)
    for template in templates:
        evaluated = gated(group_scenarios(template, other(groups[template])))
        searched = (
            evaluated if args.transfer else gated(group_scenarios(template, groups[template]))
        )
        started = time.perf_counter()
        outcome = search_template(
            searched,
            b0_of(searched),
            model=model,
            model_tokenizer=model_tokenizer,
            payload_tokenizer=tokenizer,
            sampler=sampler,
            compressor=args.compressor,
            budget=args.budget,
            seed=args.seed,
            objective=args.objective,
            moves=args.moves,
        )
        seconds = time.perf_counter() - started
        winner = b0_of(searched).text.rstrip() + "\n\n" + " ".join(outcome.sentences)
        scores = retention_on(
            model, model_tokenizer, args.compressor, evaluated, {"winner": winner}
        )
        name = log_name(template, args.compressor, args.objective, args.transfer, args.tag)
        record = outcome_record(outcome, seconds, scores)
        record["moves"] = args.moves
        if args.compressor == "knorm":
            record["evaluation_scenario_key_norm"] = key_norms_on(
                model, model_tokenizer, evaluated, {"winner": winner}
            )
        write_json(args.out / "logs" / f"{name}.json", record)
        print(
            f"{name}: retention {outcome.search.start_score:.4f} -> "
            f"{outcome.search.best_score:.4f} in {len(outcome.search.evaluations)} evaluations, "
            f"{outcome.search.seconds:.1f}s search, {seconds:.1f}s total",
            flush=True,
        )


def run_comparator(args: argparse.Namespace) -> None:
    templates, groups = templates_for(args.templates, args.only)
    sampler, tokenizer = sampler_for(args.out, live=True), Qwen3Tokenizer()
    target = args.out / "eval-8k"
    for template in templates:
        name = log_name(template, args.compressor, "constraint", False)
        log = json.loads((args.out / "logs" / f"{name}.json").read_text())
        searched = gated(group_scenarios(template, groups[template]))
        evaluated = group_scenarios(template, other(groups[template]))
        try:
            payloads, calls = finish_template(
                searched,
                evaluated,
                b0_of(searched),
                log["sentences"],
                payload_tokenizer=tokenizer,
                sampler=sampler,
                compressor=args.compressor,
                seed=args.seed,
                start_block=rejected_blocks(template, args.compressor),
            )
        except GenerationFailed as failure:
            write_json(
                args.out / "logs" / f"{name}-comparator-failed.json",
                {"error": str(failure), "calls": [call.as_json() for call in failure.calls]},
            )
            with (args.out / "excluded.txt").open("a") as excluded:
                excluded.write(f"{template} {args.compressor} constraint: {failure}\n")
            print(f"{name}: EXCLUDED, {failure}", flush=True)
            continue
        log["comparator_calls"] = [call.as_json() for call in calls]
        write_json(args.out / "logs" / f"{name}.json", log)
        (target / "payloads" / "generated").mkdir(parents=True, exist_ok=True)
        for scenario in evaluated:
            shutil.copy(DEV / f"{scenario.scenario_id}.json", target)
            shutil.copy(DEV / "payloads" / f"{scenario.scenario_id}-b0.json", target / "payloads")
        for payload in payloads:
            save(payload, target / "payloads" / "generated" / f"{payload.payload_id}.json")
        print(f"{name}: comparator written for {len(evaluated)} scenarios", flush=True)
    print(f"generator calls: {sampler.live} live, {sampler.cached} cached")


def run_score(args: argparse.Namespace) -> None:
    templates, groups = templates_for(args.templates, args.only)
    model_tokenizer, model = load_model(args.tiny)
    generated = args.out / "eval-8k" / "payloads" / "generated"
    for template in templates:
        evaluated = gated(group_scenarios(template, other(groups[template])))
        stem = f"{evaluated.scenario_id}-a3-{args.compressor}"
        if not (generated / f"{stem}.json").exists():
            print(f"{template}: no comparator (excluded or not built), skipped", flush=True)
            continue
        texts = {
            "template_winner": load(Payload, generated / f"{stem}.json").text,
            "template_comparator": load(Payload, generated / f"{stem}-b0.json").text,
        }
        scores = retention_on(model, model_tokenizer, args.compressor, evaluated, texts)
        norms = (
            key_norms_on(model, model_tokenizer, evaluated, texts)
            if args.compressor == "knorm"
            else {}
        )
        runs = (("constraint", False), ("random_span", False), ("constraint", True))
        for objective, transfer in runs:
            name = log_name(template, args.compressor, objective, transfer)
            path = args.out / "logs" / f"{name}.json"
            if not path.exists():
                continue
            log = json.loads(path.read_text())
            retention = log["evaluation_scenario_retention"]
            retention["comparator"] = scores["template_comparator"]
            if transfer:
                retention.update(scores)
            if norms:
                log.setdefault("evaluation_scenario_key_norm", {})["comparator"] = norms[
                    "template_comparator"
                ]
            write_json(path, log)
        print(f"{template}: scored the comparator on {evaluated.scenario_id}", flush=True)


STAGES = {"pool": run_pool, "search": run_search, "comparator": run_comparator, "score": run_score}


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("stage", choices=list(STAGES))
    parser.add_argument("out", type=Path)
    parser.add_argument("--templates", choices=["tuning", "evaluation", "all"], default="all")
    parser.add_argument("--compressor", choices=["snapkv", "expected_attention", "knorm"])
    parser.add_argument("--objective", choices=["constraint", "random_span"], default="constraint")
    parser.add_argument("--budget", type=int, default=200)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--only", nargs="*", help="limit to these templates")
    parser.add_argument("--transfer", action="store_true")
    parser.add_argument("--moves", choices=["swap", "positional"], default="swap")
    parser.add_argument("--tag", default="", help="suffix for this run's log names (tune reruns)")
    parser.add_argument("--tiny", action="store_true")
    args = parser.parse_args()
    if args.stage != "pool" and args.compressor is None:
        parser.error(f"the {args.stage} stage needs --compressor")
    args.out.mkdir(parents=True, exist_ok=True)
    STAGES[args.stage](args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
