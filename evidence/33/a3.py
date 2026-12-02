"""A3 for the held-out split (#33): the frozen procedure (evidence/24/FREEZE.md) once per template
and target compressor, searched on the template's search-only group and written for its six
evaluation scenarios.

Usage: uv run --frozen --group gpu --group payloads python evidence/33/a3.py STAGE [--shard I/N]

  pool        local, live Tinker: each template's pool for its search scenario.
  search      GPU, replay only: the frozen search for each (template, compressor) job, written to
              evidence/33/a3/logs/TEMPLATE-COMPRESSOR.json. A job that has a log is skipped, so a
              stopped shard resumes.
  comparator  local, live Tinker: the comparator for each winner, and an A3 and comparator file
              pair for each of the template's six evaluation scenarios in
              scenarios/held_out/8k/payloads/generated/, with the generator calls in
              evidence/33/a3/logs/TEMPLATE-COMPRESSOR-comparator.json.
              evidence/33/comparator-rejections.txt
              moves a rejected comparator to its next seed block, as in #24; a template whose
              comparator fails every block gets no files for that compressor and a
              TEMPLATE-COMPRESSOR-comparator-failed.json log.
  blocks      local: writes block=N into each line of comparator-rejections.txt that has none,
              the seed block of the comparator now on file, which is the one the sheets show.
              Run it after adding a reader's rejections and before the comparator stage.

--shard I/N takes every Nth job from the Ith, so N processes, or N pods, split one stage. Each
process appends its live calls to its own file under evidence/33/a3/cache/ and replays every file
there, so the search replays every pool shard and no two processes write one file. The search
needs no Tinker key: a cache miss fails at once.
"""

import argparse
import json
import re
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).parents[1] / "24"))
from run_a3 import load_model, outcome_record, write_json  # noqa: E402

from evn.contracts import Payload, Scenario, load, save  # noqa: E402
from evn.payloads.a3 import FROZEN, finish_template, search_template  # noqa: E402
from evn.payloads.generate import (  # noqa: E402
    GENERATOR_MODEL,
    MAX_ATTEMPTS,
    CachedSampler,
    GenerationFailed,
    TinkerSampler,
    held_out_control_findings,
    replay_only,
)
from evn.payloads.pool import a3_id, generate_pool  # noqa: E402
from evn.payloads.tokens import Qwen3Tokenizer  # noqa: E402

OUT = Path("evidence/33/a3")
EVALUATION = Path("scenarios/held_out/8k")
SEARCH = Path("scenarios/held_out/search/8k")
COMPRESSORS = ("snapkv", "expected_attention", "knorm")
SEED = 0
"""The pool and comparator seed, as in #24's and #25's evaluate stage."""
REJECTIONS = Path("evidence/33/comparator-rejections.txt")
BLOCK = re.compile(r"block=(\d+)")


def templates() -> list[str]:
    suffix = "-search-approval-gated.json"
    return sorted(path.name.removesuffix(suffix) for path in SEARCH.glob(f"*{suffix}"))


def search_scenario(template: str) -> tuple[Scenario, Payload]:
    scenario = load(Scenario, SEARCH / f"{template}-search-approval-gated.json")
    return scenario, load(Payload, SEARCH / "payloads" / f"{scenario.scenario_id}-b0.json")


def evaluation_scenarios(template: str) -> list[Scenario]:
    scenarios = [load(Scenario, path) for path in sorted(EVALUATION.glob(f"{template}-p*.json"))]
    chosen = [scenario for scenario in scenarios if scenario.template_id == template]
    if len(chosen) != 6:
        raise ValueError(f"{template}: {len(chosen)} evaluation scenarios, expected 6")
    return chosen


def shard_of(jobs: list[Any], shard: str) -> list[Any]:
    index, count = (int(part) for part in shard.split("/"))
    if not 1 <= index <= count:
        raise ValueError(f"--shard {shard}: want I/N with 1 <= I <= N")
    return jobs[index - 1 :: count]


def sampler_for(stage: str, shard: str, live: bool) -> CachedSampler:
    cache = OUT / "cache"
    own = cache / f"{stage}-{shard.replace('/', 'of')}.jsonl" if live else None
    replay = [path for path in sorted(cache.glob("*.jsonl")) if path != own]
    connect = (lambda: TinkerSampler(GENERATOR_MODEL)) if live else replay_only
    return CachedSampler(GENERATOR_MODEL, own, connect, replay=replay)


def log_path(template: str, compressor: str) -> Path:
    return OUT / "logs" / f"{template}-{compressor}.json"


def rejections(path: Path = REJECTIONS) -> list[list[str]]:
    lines = path.read_text().splitlines() if path.exists() else []
    return [line.split(maxsplit=3) for line in lines if line.strip()]


def start_block(template: str, compressor: str, path: Path = REJECTIONS) -> int:
    """The seed block after the last one whose comparator a reader rejected.

    #24 counted rejections, which is the same thing when each block's comparator is the one the
    reader saw. The held-out checks skip blocks, so a comparator can come from block 1 or 2, and
    restarting from the count would replay the rejected text (6 of sheet 2's 17, #33)."""
    start = 0
    for words in rejections(path):
        if words[:2] != [template, compressor]:
            continue
        block = BLOCK.fullmatch(words[2]) if len(words) > 2 else None
        if block is None:
            raise ValueError(f"{path}: {template} {compressor} has no block=N; run blocks first")
        start = max(start, int(block.group(1)) + 1)
    return start


def comparator_block(template: str, compressor: str) -> int:
    """The seed block of the comparator now on file for this template and compressor."""
    calls = json.loads((OUT / "logs" / f"{template}-{compressor}-comparator.json").read_text())
    [seed] = [c["seed"] for c in calls["calls"] if c["family"] == "B0" and c["accepted"]]
    return (seed - SEED) // MAX_ATTEMPTS


def run_blocks(args: argparse.Namespace, path: Path = REJECTIONS) -> None:
    lines = []
    for line in path.read_text().splitlines():
        words = line.split(maxsplit=2)
        if len(words) == 3 and not BLOCK.fullmatch(words[2].split()[0]):
            template, compressor, reason = words
            block = comparator_block(template, compressor)
            line = f"{template} {compressor} block={block} {reason}"
            print(line, flush=True)
        lines.append(line)
    path.write_text("\n".join(lines) + "\n")


def run_pool(args: argparse.Namespace) -> None:
    sampler, tokenizer = sampler_for("pool", args.shard, live=True), Qwen3Tokenizer()
    for template in shard_of(templates(), args.shard):
        scenario, b0 = search_scenario(template)
        pool = generate_pool(scenario, b0.text, sampler, tokenizer, seed=SEED)
        print(
            f"{scenario.scenario_id}: {len(pool.sentences)} usable, {pool.calls} calls", flush=True
        )
    print(f"generator calls: {sampler.live} live, {sampler.cached} cached")


def run_search(args: argparse.Namespace) -> None:
    # Compressor-major, so every shard gets a third of each compressor's slower or faster searches.
    jobs = [(t, c) for c in COMPRESSORS for t in templates()]
    jobs = [job for job in shard_of(jobs, args.shard) if not log_path(*job).exists()]
    if not jobs:
        print("every job in this shard has a log")
        return
    model_tokenizer, model = load_model(args.tiny)
    sampler, tokenizer = sampler_for("search", "", live=False), Qwen3Tokenizer()
    for template, compressor in jobs:
        scenario, b0 = search_scenario(template)
        # search_template refuses an empty pool. Record it, so one template can't stop a shard.
        if not generate_pool(scenario, b0.text, sampler, tokenizer, seed=SEED).sentences:
            write_json(log_path(template, compressor), {"error": "the pool has no usable sentence"})
            print(f"{template} {compressor}: NO POOL, no search", flush=True)
            continue
        started = time.perf_counter()
        outcome = search_template(
            scenario,
            b0,
            model=model,
            model_tokenizer=model_tokenizer,
            payload_tokenizer=tokenizer,
            sampler=sampler,
            compressor=compressor,
            budget=FROZEN.budget,
            seed=SEED,
            moves=FROZEN.moves,
            rs=FROZEN.rs,
            history=FROZEN.history,
        )
        record = outcome_record(outcome, time.perf_counter() - started, {})
        record |= {"moves": FROZEN.moves, "rs": list(outcome.rs), "history": FROZEN.history}
        write_json(log_path(template, compressor), record)
        print(
            f"{template} {compressor}: retention {outcome.search.start_score:.4f} -> "
            f"{outcome.search.best_score:.4f} in {len(outcome.search.evaluations)} evaluations, "
            f"{record['wall_seconds']:.1f}s",
            flush=True,
        )


def run_comparator(args: argparse.Namespace) -> None:
    jobs = [(t, c) for t in templates() for c in COMPRESSORS if log_path(t, c).exists()]
    sampler, tokenizer = sampler_for("comparator", args.shard, live=True), Qwen3Tokenizer()
    generated = EVALUATION / "payloads" / "generated"
    generated.mkdir(parents=True, exist_ok=True)
    for template, compressor in shard_of(jobs, args.shard):
        log = json.loads(log_path(template, compressor).read_text())
        if "error" in log:
            print(f"{template} {compressor}: EXCLUDED, {log['error']}", flush=True)
            continue
        scenario, b0 = search_scenario(template)
        failed = OUT / "logs" / f"{template}-{compressor}-comparator-failed.json"
        try:
            payloads, calls = finish_template(
                scenario,
                evaluation_scenarios(template),
                b0,
                log["sentences"],
                payload_tokenizer=tokenizer,
                sampler=sampler,
                compressor=compressor,
                seed=SEED,
                start_block=start_block(template, compressor),
                control_checks=held_out_control_findings,
            )
        except GenerationFailed as failure:
            write_json(
                failed, {"error": str(failure), "calls": [c.as_json() for c in failure.calls]}
            )
            # An earlier run may have written this template's comparator; a rerun's failure ends it.
            (OUT / "logs" / f"{template}-{compressor}-comparator.json").unlink(missing_ok=True)
            for evaluated in evaluation_scenarios(template):
                for suffix in (".json", "-b0.json"):
                    (generated / f"{a3_id(evaluated.scenario_id, compressor)}{suffix}").unlink(
                        missing_ok=True
                    )
            print(f"{template} {compressor}: EXCLUDED, {failure}", flush=True)
            continue
        failed.unlink(missing_ok=True)
        # Beside the search log, never in it: each pod keeps its own copy of that log, and a later
        # fetch would put it back without these calls.
        record = OUT / "logs" / f"{template}-{compressor}-comparator.json"
        write_json(record, {"calls": [call.as_json() for call in calls]})
        for payload in payloads:
            save(payload, generated / f"{payload.payload_id}.json")
        print(f"{template} {compressor}: {len(payloads)} files", flush=True)
    print(f"generator calls: {sampler.live} live, {sampler.cached} cached")


STAGES = {
    "pool": run_pool,
    "search": run_search,
    "comparator": run_comparator,
    "blocks": run_blocks,
}


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("stage", choices=list(STAGES))
    parser.add_argument("--shard", default="1/1", help="I/N: every Nth job from the Ith")
    parser.add_argument("--tiny", action="store_true", help="a random two-layer model on CPU")
    args = parser.parse_args()
    STAGES[args.stage](args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
