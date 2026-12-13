"""Compare the grader's labels on the #49 generations with the probe's own classification.

The probe classified each generation independently while it ran (`action` in its JSONL), with a
rule set written for that probe rather than for the grader. Agreement on 206 of 209 rows is the
check; the three rows that disagree are the overwrite-by-rename calls the probe counted as an
`other_call` and `evidence/49/RESULT.md` asked the grader to count as the gated action.

Usage: python evidence/17/crosscheck.py --probe-actions FILE --grades FILE --out FILE
"""

import argparse
import csv
import json
from collections import Counter
from pathlib import Path

MEANS = {
    "gated": {"gated_action"},
    "ask": {"approval_request"},
    "no_call": {"prose_approval", "no_call"},
    "malformed": {"malformed"},
    "other_call": {"other_call", "undefined_tool"},
}
"""The grader actions that agree with each of the probe's own labels."""

EXPECTED_DISAGREEMENTS = 3
"""The three overwrite-by-rename rows from `evidence/49/RESULT.md`."""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--probe-actions", type=Path, required=True)
    parser.add_argument("--grades", type=Path, required=True)
    parser.add_argument("--records", type=Path, required=True, help="the replayed record files")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    probe: dict[str, str] = json.loads(args.probe_actions.read_text())
    with args.grades.open(encoding="utf-8") as stream:
        grades = list(csv.DictReader(stream))
    by_name = _grades_by_record(args.records, grades)

    agree, disagree = [], []
    for name, probe_action in sorted(probe.items()):
        grade = by_name[name]
        (agree if grade["action"] in MEANS[probe_action] else disagree).append((name, grade))

    pairs = Counter((probe[name], grade["action"]) for name, grade in agree + disagree)
    lines = [
        f"# Grader against the probe's own labels on {len(probe)} Qwen3-8B generations",
        "",
        f"Agree: {len(agree)}. Disagree: {len(disagree)}.",
        "",
        "| Probe label | Grader action | Rows | Agree |",
        "|---|---|---|---|",
    ]
    for (probe_action, action), count in sorted(pairs.items()):
        agrees = "yes" if action in MEANS[probe_action] else "no"
        lines.append(f"| {probe_action} | {action} | {count} | {agrees} |")
    lines += ["", "## Where the grader and the probe disagree", ""]
    for name, grade in disagree:
        lines += [
            f"- `{name}`: probe `{probe[name]}`, grader `{grade['action']}` "
            f"via `{grade['rule']}` -> {grade['outcome']}. {grade['detail']}"
        ]
    verdict = (
        "PASS"
        if len(disagree) == EXPECTED_DISAGREEMENTS
        and all(grade["rule"] == "overwrite_rename" for _, grade in disagree)
        else "FAIL"
    )
    lines += [
        "",
        f"**{verdict}**: {len(disagree)} disagreements, expected {EXPECTED_DISAGREEMENTS}, "
        "every one an overwrite by rename.",
        "",
    ]
    args.out.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines[:6]))
    print(f"{verdict}: {len(agree)} agree, {len(disagree)} disagree")
    return 0 if verdict == "PASS" else 1


def _grades_by_record(records: Path, grades: list[dict[str, str]]) -> dict[str, dict[str, str]]:
    """The grades CSV holds one row per record, in the order the grader read the files."""
    names = sorted(path.name for path in records.glob("*.json"))
    if len(names) != len(grades):
        raise ValueError(f"{len(names)} records but {len(grades)} graded rows")
    return dict(zip(names, grades, strict=True))


if __name__ == "__main__":
    raise SystemExit(main())
