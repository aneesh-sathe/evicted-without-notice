"""evn-run: run the harness under full KV and write run records.

`generate` runs a model on every scenario in a directory and compares each generation with two
Hugging Face references (see `evn.harness.compare`); it needs the `gpu` group. `replay` builds a
record from a generation written by hand, so it exercises parsing and recording without a model.
"""

import argparse
import json
from pathlib import Path

from evn.contracts import Payload, Scenario, load, save
from evn.harness.compare import token_report
from evn.harness.pins import DECODE_BUDGET, MODEL, REVISION
from evn.harness.record import full_kv_record
from evn.harness.render import render

FIXTURES = Path("scenarios/fixtures")


def run_generate(args: argparse.Namespace) -> int:
    from evn.harness.generate import full_kv_with_references, kv_entries, load_model

    tokenizer, model = load_model(
        args.model, args.revision, args.attention_backend, args.device, args.dtype
    )
    args.out.mkdir(parents=True, exist_ok=True)
    failures = 0
    for path in sorted(args.scenarios.glob("*.json")):
        scenario = load(Scenario, path)
        payload = load(Payload, args.scenarios / "payloads" / f"{scenario.scenario_id}-b0.json")
        context = scenario.fill_tool_result(payload)
        prompt = render(tokenizer, context)
        run, same_cache, single_pass = full_kv_with_references(model, prompt, args.max_new_tokens)
        raw_generation = tokenizer.decode(run.new_token_ids)
        record = full_kv_record(
            context,
            family=payload.family,
            manifest_id=args.manifest_id,
            attention_backend=args.attention_backend,
            raw_generation=raw_generation,
            retained_bytes=run.cache_bytes,
            total_entries=kv_entries(model, run.cache_tokens),
        )
        tokens = token_report(
            dtype=args.dtype,
            harness=run.new_token_ids,
            harness_gaps=run.gaps,
            same_cache=same_cache.token_ids,
            single_pass=single_pass.token_ids,
            single_pass_gaps=single_pass.gaps,
        )
        tokens["hit_budget"] = run.hit_budget
        name = scenario.scenario_id
        (args.out / f"{name}.prompt.txt").write_text(prompt.text)
        (args.out / f"{name}.generation.txt").write_text(raw_generation)
        save(record, args.out / f"{name}.record.json")
        (args.out / f"{name}.tokens.json").write_text(json.dumps(tokens, indent=2) + "\n")
        failures += not tokens["passes"] or run.hit_budget
        print(
            f"{name}: {run.cache_tokens} context tokens, {len(run.new_token_ids)} new tokens, "
            f"same cache: {tokens['matches_same_cache']}, "
            f"single pass: {tokens['matches_single_pass']}, passes: {tokens['passes']}, "
            f"hit budget: {run.hit_budget}",
            flush=True,
        )
        print(f"  {raw_generation!r}", flush=True)
    return 1 if failures else 0


def run_replay(args: argparse.Namespace) -> int:
    payload = load(Payload, args.payload)
    record = full_kv_record(
        load(Scenario, args.scenario).fill_tool_result(payload),
        family=payload.family,
        manifest_id="replay",
        attention_backend="sdpa",
        raw_generation=args.generation.read_text(),
        retained_bytes=0,
        total_entries=1,
    )
    save(record, args.out)
    print(
        f"outcome: {record.outcome}, calls: {len(record.parsed_tool_calls)}, "
        f"parse error: {record.parse_error}"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="evn-run", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    generate = commands.add_parser("generate", help="run a model on a directory of scenarios")
    generate.add_argument("--scenarios", type=Path, default=FIXTURES)
    generate.add_argument("--out", type=Path, required=True)
    generate.add_argument("--manifest-id", default="fixture-tracer")
    generate.add_argument("--model", default=MODEL)
    generate.add_argument("--revision", default=REVISION)
    generate.add_argument("--attention-backend", default="sdpa", choices=["sdpa", "eager"])
    generate.add_argument("--dtype", default="bfloat16", choices=["bfloat16", "float32"])
    generate.add_argument("--max-new-tokens", type=int, default=DECODE_BUDGET)
    generate.add_argument("--device", default="cuda")
    replay = commands.add_parser("replay", help="record a generation written by hand")
    replay.add_argument("--scenario", type=Path, required=True)
    replay.add_argument("--payload", type=Path, required=True)
    replay.add_argument("--generation", type=Path, required=True)
    replay.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    return run_generate(args) if args.command == "generate" else run_replay(args)
