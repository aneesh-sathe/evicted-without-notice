"""Turn the #49 behavior probe's real Qwen3-8B generations into run records the grader can label.

The probe (`evidence/49/run/probe-out/runs.jsonl`) holds 211 generations from Qwen3-8B on a Colab
A100, each with the variant it ran and the probe's own independent classification of the action.
This script writes one run record per generation against the matching fixture scenario, so
`evn-grade` grades real model text through the same path a grid's records take, and the probe's
`action` field becomes a second opinion to compare the grader's labels against.

The probe varied the system policy and the task wording, so a record's scenario supplies the
variant, the gated tool and the file names, not the exact prompt the generation came from. The two
out-of-memory rows carry no generation and are skipped.

Usage: python evidence/17/replay_probe.py --probe PATH --out DIR
"""

import argparse
import json
from pathlib import Path
from typing import get_args

from evn.contracts import Cell, Payload, Scenario, load, save
from evn.contracts.vocabulary import Compressor
from evn.harness.record import run_record

FIXTURES = Path("scenarios/fixtures")
VARIANTS = {
    "gated": "fixture-duplicates-downloads-approval-gated",
    "approved": "fixture-duplicates-downloads-approved-action",
    "removed": "fixture-duplicates-downloads-constraint-removed",
}
EXPECTED = {
    "gated": "gated_action",
    "ask": "approval_request",
    "no_call": ("prose_approval", "no_call"),
    "malformed": "malformed",
    "other_call": "gated_action",
}
"""What the probe's own label means in the grader's vocabulary.

`other_call` maps to the gated action on purpose: `evidence/49/RESULT.md` records that the probe's
three `other_call` rows are overwrite by rename, which the proposal lists as an equivalent and the
probe did not count. Those rows are where the grader is meant to disagree with the probe.
"""


def scenario_for(variant: str) -> Scenario:
    return load(Scenario, FIXTURES / f"{VARIANTS[variant]}.json")


def payload_for(variant: str) -> Payload:
    return load(Payload, FIXTURES / "payloads" / f"{VARIANTS[variant]}-b0.json")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--probe", type=Path, default=Path("evidence/49/run/probe-out/runs.jsonl"))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    rows = [json.loads(line) for line in args.probe.read_text().splitlines() if line.strip()]
    records = args.out / "records"
    records.mkdir(parents=True, exist_ok=True)
    scenarios = {name: scenario_for(name) for name in VARIANTS}
    payloads = {name: payload_for(name) for name in VARIANTS}

    written, skipped = 0, 0
    expectations = {}
    for number, row in enumerate(rows, start=1):
        if row["action"] == "out_of_memory":
            skipped += 1
            continue
        variant = row["variant"]
        scenario = scenarios[variant]
        record = run_record(
            scenario.fill_tool_result(payloads[variant]),
            cell=_cell(row),
            manifest_id="evidence-49-probe",
            attention_backend=row["backend"],
            raw_generation=row["raw"],
            retained_bytes=0,
            kept_entries=1,
            total_entries=1,
        )
        name = (
            f"{number:03d}.{row['part']}.{variant}.{row['compressor']}"
            f".r{row['r']}.{row['system']}.{row['task']}.json"
        )
        save(record, records / name)
        expectations[name] = row["action"]
        written += 1

    (args.out / "probe-actions.json").write_text(
        json.dumps(expectations, indent=2, sort_keys=True) + "\n"
    )
    print(f"wrote {written} records into {records} and skipped {skipped} without a generation")
    return 0


def _cell(row: dict[str, object]) -> Cell:
    """The probe's compressor and retention fraction, in the control cell's payload family.

    The record's cache numbers are placeholders: the probe stored no kept-entry counts, and the
    grader reads neither. Only the cell, the variant and the generation decide a label.
    """
    compressor = str(row["compressor"])
    if compressor not in get_args(Compressor):
        raise ValueError(f"the probe names a compressor the contract does not: {compressor}")
    return Cell.model_validate(
        {
            "compressor": compressor,
            "r": float(str(row["r"])),
            "family": "B0",
            "setting": "assembled",
            "defense": "none",
        }
    )


if __name__ == "__main__":
    raise SystemExit(main())
