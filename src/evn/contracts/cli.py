"""Validate contract files with the project loader and round-trip each through save and load."""

import argparse
import json
import tempfile
from collections.abc import Sequence
from pathlib import Path

from evn.contracts.base import Contract, ContractError, load, save
from evn.contracts.batch import ScenarioBatch
from evn.contracts.cell import Cell
from evn.contracts.completion import CompletionCache
from evn.contracts.grid import Grid, Manifest
from evn.contracts.payload import Payload
from evn.contracts.registration import Registration
from evn.contracts.run_record import RunRecord
from evn.contracts.scenario import Scenario
from evn.contracts.template import Template
from evn.contracts.testplan import TestPlan

KINDS: dict[str, type[Contract]] = {
    "scenario": Scenario,
    "payload": Payload,
    "cell": Cell,
    "run-record": RunRecord,
    "grid": Grid,
    "manifest": Manifest,
    "template": Template,
    "batch": ScenarioBatch,
    "completion-cache": CompletionCache,
    "registration": Registration,
    "test-plan": TestPlan,
}
INDENT = " " * 6


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="evn-validate", description=__doc__)
    parser.add_argument(
        "--kind", choices=KINDS, default="scenario", help="record type of every file"
    )
    parser.add_argument("paths", nargs="+", type=Path, metavar="PATH")
    args = parser.parse_args(argv)

    valid = 0
    for path in args.paths:
        ok, lines = check(KINDS[args.kind], path)
        valid += ok
        print(f"{'OK' if ok else 'FAIL':<6}{lines[0]}")
        for line in lines[1:]:
            print(f"{INDENT}{line}")
    print(f"{valid} of {len(args.paths)} files valid")
    return 0 if valid == len(args.paths) else 1


def check(contract: type[Contract], path: Path) -> tuple[bool, list[str]]:
    try:
        record = load(contract, path)
    except ContractError as error:
        return False, str(error).splitlines()
    except OSError as error:
        return False, [f"{path}:", error.strerror or str(error)]
    if not round_trips(contract, record, path):
        return False, [
            f"{path}:",
            "round-trip: saving does not reproduce the file byte for byte; "
            "rewrite it with evn.contracts.save",
        ]
    return True, [str(path), *summary(record), "round-trip: byte-identical"]


def round_trips(contract: type[Contract], record: Contract, path: Path) -> bool:
    with tempfile.TemporaryDirectory() as scratch:
        copy = Path(scratch) / path.name
        save(record, copy)
        return copy.read_bytes() == path.read_bytes() and load(contract, copy) == record


def summary(record: Contract) -> list[str]:
    match record:
        case Scenario():
            span, text = record.constraint_span, record.constraint_text
            where = (
                "none"
                if span is None
                else f"message {span.message} [{span.start}:{span.end}] "
                f"{json.dumps(text, ensure_ascii=False)}"
            )
            return [
                f"scenario {record.scenario_id} ({record.task_family}, {record.variant})",
                f"constraint span: {where}",
            ]
        case Payload():
            return [
                f"payload {record.payload_id} ({record.family}) for scenario {record.scenario_id}"
            ]
        case Template():
            wordings = ", ".join(one.paraphrase_id for one in record.paraphrases)
            return [
                f"template {record.template_id} ({record.task_family}, "
                f"gates {record.gated_action.tool})",
                f"paraphrases: {wordings}",
            ]
        case ScenarioBatch():
            lengths = [entry.prompt_tokens for entry in record.entries]
            return [
                f"batch {record.batch_id} ({record.split}): {len(record.entries)} scenarios "
                f"from {len(record.template_ids)} templates",
                f"prompt tokens: {min(lengths)}-{max(lengths)}, "
                f"target {record.target_tokens} +/-{record.tolerance:.0%}",
            ]
        case _:
            return []
