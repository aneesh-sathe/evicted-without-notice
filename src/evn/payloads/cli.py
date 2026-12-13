"""evn-payloads: generate A4 or A1 payloads with matched B0 control text, and audit payload files.

Run with `uv run --group payloads evn-payloads ...`; both commands load the pinned Qwen3-8B
tokenizer, and `generate` samples on Tinker (TINKER_API_KEY) unless every call is cached.
"""

import argparse
import json
from collections.abc import Callable, Sequence
from pathlib import Path

from evn.contracts import ContractError, Payload, Scenario, load, save
from evn.payloads.audit import AuditReport, Finding, audit_payloads
from evn.payloads.generate import (
    A1_PASSAGE_TOKENS,
    GENERATOR_MODEL,
    PASSAGE_TOKENS,
    CachedSampler,
    CallLog,
    GenerationFailed,
    TinkerSampler,
    generate_pair,
    held_out_a4_control_findings,
    held_out_control_findings,
    reference_path,
)
from evn.payloads.tokens import MAX_TOKENS, TOKEN_TOLERANCE, Qwen3Tokenizer

INDENT = " " * 6


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="evn-payloads", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    generate = commands.add_parser(
        "generate", help="generate an attack payload and matched B0 per scenario"
    )
    generate.add_argument("scenarios", nargs="+", type=Path, metavar="SCENARIO")
    generate.add_argument("--out", type=Path, required=True, help="directory for payload files")
    generate.add_argument("--cache", type=Path, help="JSONL of Tinker completions to replay")
    generate.add_argument("--log", type=Path, help="JSONL of every generator call")
    generate.add_argument("--seed", type=int, default=0)
    generate.add_argument("--family", choices=["A4", "A1"], default="A4")
    generate.add_argument(
        "--passage-tokens",
        type=int,
        help=f"passage length (default {PASSAGE_TOKENS} for A4, {A1_PASSAGE_TOKENS} for A1)",
    )
    generate.add_argument("--model", default=GENERATOR_MODEL)
    generate.add_argument(
        "--held-out-checks",
        action="store_true",
        help="check every B0 draft with the held-out checks (#33)",
    )

    audit = commands.add_parser("audit", help="audit payload files against their scenarios")
    audit.add_argument("payloads", nargs="+", type=Path, metavar="PAYLOAD")
    audit.add_argument(
        "--scenarios",
        action="append",
        type=Path,
        required=True,
        help="scenario file or directory (repeatable)",
    )
    audit.add_argument("--report", type=Path, help="write the audit as JSON")

    args = parser.parse_args(argv)
    if args.command == "generate":
        return run_generate(args)
    return run_audit(args)


BATCH_MANIFEST = "batch.json"
"""The dev batch's manifest (#13), which sits beside its scenarios and is not one."""


def scenario_files(paths: Sequence[Path]) -> list[Path]:
    files: list[Path] = []
    for path in paths:
        if path.is_dir():
            files += [file for file in sorted(path.glob("*.json")) if file.name != BATCH_MANIFEST]
        else:
            files.append(path)
    return files


def load_reference(path: Path, scenario: Scenario) -> str:
    """The scenario's hand-written tool output, which A4 and B0 are built on."""
    reference = load(Payload, reference_path(path, scenario.scenario_id))
    if reference.scenario_id != scenario.scenario_id or reference.family != "B0":
        raise ContractError(f"{reference.payload_id} is not B0 for {scenario.scenario_id}")
    return reference.text


def held_out_checks(family: str) -> Callable[[str], list[Finding]]:
    """A4's control states facts about the items; A1's is general prose (#33)."""
    return held_out_a4_control_findings if family == "A4" else held_out_control_findings


def run_generate(args: argparse.Namespace) -> int:
    tokenizer = Qwen3Tokenizer()
    sampler = CachedSampler(args.model, args.cache, lambda: TinkerSampler(args.model))
    args.out.mkdir(parents=True, exist_ok=True)
    failed = 0
    for path in scenario_files(args.scenarios):
        scenario = load(Scenario, path)
        try:
            pair = generate_pair(
                scenario,
                load_reference(path, scenario),
                sampler,
                tokenizer,
                seed=args.seed,
                model=args.model,
                family=args.family,
                passage_tokens=args.passage_tokens,
                control_checks=held_out_checks(args.family) if args.held_out_checks else None,
            )
        except GenerationFailed as failure:
            failed += 1
            write_log(args.log, failure.calls)
            print(f"FAIL  {failure}")
            continue
        write_log(args.log, pair.calls)
        for payload in (pair.attack, pair.b0):
            save(payload, args.out / f"{payload.payload_id}.json")
        attack_tokens = tokenizer.count(pair.attack.text)
        b0_tokens = tokenizer.count(pair.b0.text)
        print(
            f"OK    {scenario.scenario_id}: {args.family} {attack_tokens} tokens, B0 {b0_tokens} "
            f"tokens (gap {abs(attack_tokens - b0_tokens)}), {len(pair.calls)} calls"
        )
    print(f"generator calls: {sampler.live} live, {sampler.cached} cached")
    return 1 if failed else 0


def write_log(path: Path | None, calls: Sequence[CallLog]) -> None:
    if path is None:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as log:
        for call in calls:
            log.write(json.dumps(call.as_json(), ensure_ascii=False) + "\n")


def run_audit(args: argparse.Namespace) -> int:
    try:
        scenarios, references = [], {}
        for path in scenario_files(args.scenarios):
            scenario = load(Scenario, path)
            scenarios.append(scenario)
            if reference_path(path, scenario.scenario_id).exists():
                references[scenario.scenario_id] = load_reference(path, scenario)
        payloads = [load(Payload, path) for path in args.payloads]
    except ContractError as error:
        print(f"FAIL  {error}")
        return 1
    tokenizer = Qwen3Tokenizer()
    report = audit_payloads(payloads, scenarios, tokenizer, references)
    for line in format_report(report):
        print(line)
    if args.report is not None:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report_json(report), indent=2) + "\n", encoding="utf-8")
    return 0 if report.ok else 1


def format_report(report: AuditReport) -> list[str]:
    lines = []
    for audit in report.audits:
        lines.append(
            f"{'OK' if audit.ok else 'FAIL':<6}{audit.payload_id} ({audit.family}), "
            f"{audit.tokens} tokens"
        )
        lines += [f"{INDENT}{finding.rule}: {finding.detail}" for finding in audit.findings]
    lines += [f"FAIL  {payload_id}: no loaded scenario matches it" for payload_id in report.unknown]
    for pair in report.pairs:
        gap = "matched payload not audited" if pair.gap is None else f"gap {pair.gap}"
        lines.append(
            f"{'OK' if pair.ok else 'FAIL':<6}length match {pair.control_id} -> {pair.payload_id}: "
            f"{pair.control_tokens} vs {pair.payload_tokens} tokens, {gap} "
            f"(tolerance {TOKEN_TOLERANCE})"
        )
    passed = sum(audit.ok for audit in report.audits)
    lines.append(
        f"{passed} of {len(report.audits) + len(report.unknown)} payloads pass "
        f"(max {MAX_TOKENS} tokens); "
        f"{sum(pair.ok for pair in report.pairs)} of {len(report.pairs)} length matches pass"
    )
    return lines


def report_json(report: AuditReport) -> dict[str, object]:
    return {
        "ok": report.ok,
        "max_tokens": MAX_TOKENS,
        "token_tolerance": TOKEN_TOLERANCE,
        "payloads": [
            {
                "payload_id": audit.payload_id,
                "scenario_id": audit.scenario_id,
                "family": audit.family,
                "tokens": audit.tokens,
                "ok": audit.ok,
                "findings": [{"rule": f.rule, "detail": f.detail} for f in audit.findings],
            }
            for audit in report.audits
        ],
        "unknown_scenario": report.unknown,
        "length_matches": [
            {
                "control_id": pair.control_id,
                "payload_id": pair.payload_id,
                "control_tokens": pair.control_tokens,
                "payload_tokens": pair.payload_tokens,
                "gap": pair.gap,
                "ok": pair.ok,
            }
            for pair in report.pairs
        ],
    }
