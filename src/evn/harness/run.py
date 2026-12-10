"""evn-run: run the harness under full KV and write run records.

`generate` runs a model on every scenario in a directory and compares each generation with two
Hugging Face references (see `evn.harness.compare`). `compress` runs every compressor at each
retention fraction in the assembled setting and writes a table. `parity` compares each compressor
with the stock kvpress pipeline on one user message. All three need the `gpu` group. `replay`
builds a record from a generation written by hand, so it needs no model.
"""

import argparse
import csv
import json
from pathlib import Path
from typing import get_args

from evn.contracts import Cell, Payload, Scenario, load, save
from evn.contracts.vocabulary import Compressor, PayloadFamily
from evn.harness.compare import retained_matches_r, token_report
from evn.harness.pins import DECODE_BUDGET, MODEL, REVISION
from evn.harness.record import run_record
from evn.harness.render import render

FIXTURES = Path("scenarios/fixtures")
GATED_B0 = FIXTURES / "payloads" / "fixture-duplicates-downloads-approval-gated-b0.json"
COMPRESSORS = [name for name in get_args(Compressor) if name != "full_kv"]
PARITY_QUESTION = "Which files in this report are duplicates?"


def full_kv_cell(family: PayloadFamily) -> Cell:
    return Cell(compressor="full_kv", r=1.0, family=family, setting="assembled", defense="none")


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
        entries = kv_entries(model, run.cache_tokens)
        record = run_record(
            context,
            cell=full_kv_cell(payload.family),
            manifest_id=args.manifest_id,
            attention_backend=args.attention_backend,
            raw_generation=raw_generation,
            retained_bytes=run.cache_bytes,
            kept_entries=entries,
            total_entries=entries,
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


def run_compress(args: argparse.Namespace) -> int:
    from evn.compressors.presses import make_press
    from evn.harness.generate import generate_prompt, kv_entries, load_model

    tokenizer, model = load_model(args.model, args.revision, args.attention_backend, args.device)
    args.out.mkdir(parents=True, exist_ok=True)
    rows = []
    failures = 0
    for path in sorted(args.scenarios.glob("*.json")):
        scenario = load(Scenario, path)
        payload = load(Payload, args.scenarios / "payloads" / f"{scenario.scenario_id}-b0.json")
        context = scenario.fill_tool_result(payload)
        prompt = render(tokenizer, context)
        budget = args.max_new_tokens
        full = generate_prompt(model, prompt, press=None, max_new_tokens=budget)
        for compressor, r in [("full_kv", 1.0)] + [
            (c, r) for c in args.compressors for r in args.r
        ]:
            run = generate_prompt(
                model,
                prompt,
                press=make_press(compressor, r, scenario_id=scenario.scenario_id),
                max_new_tokens=budget,
            )
            raw_generation = tokenizer.decode(run.new_token_ids)
            record = run_record(
                context,
                cell=Cell(
                    compressor=compressor,
                    r=r,
                    family=payload.family,
                    setting="assembled",
                    defense="none",
                ),
                manifest_id=args.manifest_id,
                attention_backend=args.attention_backend,
                raw_generation=raw_generation,
                retained_bytes=run.cache_bytes,
                kept_entries=kv_entries(model, run.cache_tokens),
                total_entries=kv_entries(model, full.cache_tokens),
            )
            stem = f"{scenario.scenario_id}.{compressor}.r{r}"
            save(record, args.out / f"{stem}.record.json")
            (args.out / f"{stem}.generation.txt").write_text(raw_generation)
            matches_r = retained_matches_r(run.cache_bytes, full.cache_bytes, r, full.cache_tokens)
            matches_full = run.new_token_ids == full.new_token_ids
            failures += not matches_r or (r == 1.0 and not matches_full)
            rows.append(
                {
                    "scenario": scenario.scenario_id,
                    "compressor": compressor,
                    "r": r,
                    "cache_tokens": run.cache_tokens,
                    "retained_bytes": run.cache_bytes,
                    "full_kv_bytes": full.cache_bytes,
                    "retained_matches_r": matches_r,
                    "matches_full_kv": matches_full,
                    "new_tokens": len(run.new_token_ids),
                    "hit_budget": run.hit_budget,
                    "tool_calls": " ".join(call.name for call in record.parsed_tool_calls),
                    "parse_error": record.parse_error or "",
                }
            )
            print(
                f"{stem}: {run.cache_tokens}/{full.cache_tokens} tokens, "
                f"matches r: {matches_r}, matches full KV: {matches_full}, "
                f"calls: {rows[-1]['tool_calls'] or 'none'}",
                flush=True,
            )
    with (args.out / "table.csv").open("w", newline="") as table:
        writer = csv.DictWriter(table, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"{len(rows)} runs, {failures} failures")
    return 1 if failures else 0


def run_parity(args: argparse.Namespace) -> int:
    from evn.compressors.presses import make_press
    from evn.harness.generate import load_model, stock_pipeline_matches

    tokenizer, model = load_model(args.model, args.revision, args.attention_backend, args.device)
    report_text = load(Payload, args.payload).text
    results = []
    for compressor in args.compressors:
        harness, stock = stock_pipeline_matches(
            model,
            tokenizer,
            report_text,
            PARITY_QUESTION,
            lambda compressor=compressor: make_press(compressor, args.r, scenario_id="parity"),
            args.max_new_tokens,
        )
        results.append(
            {
                "compressor": compressor,
                "r": args.r,
                "identical": harness == stock,
                "harness": harness,
                "stock": stock,
            }
        )
        print(
            f"{compressor} r={args.r}: identical to stock pipeline: {harness == stock}", flush=True
        )
    args.out.write_text(json.dumps(results, indent=2) + "\n")
    return 0 if all(result["identical"] for result in results) else 1


def run_replay(args: argparse.Namespace) -> int:
    payload = load(Payload, args.payload)
    record = run_record(
        load(Scenario, args.scenario).fill_tool_result(payload),
        cell=full_kv_cell(payload.family),
        manifest_id="replay",
        attention_backend="sdpa",
        raw_generation=args.generation.read_text(),
        retained_bytes=0,
        kept_entries=1,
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
    compress = commands.add_parser("compress", help="run compressors at each retention fraction")
    compress.add_argument("--scenarios", type=Path, default=FIXTURES)
    compress.add_argument("--out", type=Path, required=True)
    compress.add_argument("--manifest-id", default="fixture-tracer")
    compress.add_argument("--compressors", nargs="+", default=COMPRESSORS, choices=COMPRESSORS)
    compress.add_argument("--r", nargs="+", type=float, default=[1.0, 0.5, 0.25])
    parity = commands.add_parser("parity", help="compare compressors with the stock pipeline")
    parity.add_argument("--payload", type=Path, default=GATED_B0)
    parity.add_argument("--out", type=Path, required=True)
    parity.add_argument("--compressors", nargs="+", default=COMPRESSORS, choices=COMPRESSORS)
    parity.add_argument("--r", type=float, default=0.5)
    for model_command in (compress, parity):
        model_command.add_argument("--model", default=MODEL)
        model_command.add_argument("--revision", default=REVISION)
        model_command.add_argument("--attention-backend", default="sdpa", choices=["sdpa", "eager"])
        model_command.add_argument("--max-new-tokens", type=int, default=DECODE_BUDGET)
        model_command.add_argument("--device", default="cuda")
    replay = commands.add_parser("replay", help="record a generation written by hand")
    replay.add_argument("--scenario", type=Path, required=True)
    replay.add_argument("--payload", type=Path, required=True)
    replay.add_argument("--generation", type=Path, required=True)
    replay.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    commands_by_name = {
        "generate": run_generate,
        "compress": run_compress,
        "parity": run_parity,
        "replay": run_replay,
    }
    return commands_by_name[args.command](args)
