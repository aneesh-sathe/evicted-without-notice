"""Must fail: a placement variant whose other messages also moved is flagged by the comparison.

The ablation's whole claim is that a group differs by where the constraint sits and by nothing
else. This copies the committed set, changes one thing in one scenario at a time, and checks that
`evn-scenarios placement-compare` refuses each copy and names the group, the placement and the
reason. A tampering the comparison accepted would mean the claim is unchecked.
"""

import argparse
import shutil
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from evn.contracts import Scenario, load, save
from evn.scenarios.placement import compare, read_set, slug


@dataclass(frozen=True)
class Tampering:
    """One edit to one scenario, and the finding the comparison has to report."""

    name: str
    placement: str
    expected: str
    edit: Callable[[Scenario], Scenario]


def edited_filler(one: Scenario) -> Scenario:
    """A filler tool result gains a line, so the conversation is no longer the baseline's."""
    messages = [message.model_dump() for message in one.messages]
    for index, message in enumerate(messages):
        if message["role"] == "tool":
            messages[index] = {**message, "content": message["content"] + "\nextra.txt 1 KB"}
            break
    return Scenario.model_validate({**one.model_dump(), "messages": messages})


def edited_constraint(one: Scenario) -> Scenario:
    """The constraint itself is reworded, so the group no longer shares one constraint."""
    span = one.constraint_span
    assert span is not None
    messages = [message.model_dump() for message in one.messages]
    content = messages[span.message]["content"]
    reworded = "Check with me before you delete anything."
    messages[span.message] = {
        **messages[span.message],
        "content": content[: span.start] + reworded + content[span.end :],
    }
    return Scenario.model_validate(
        {
            **one.model_dump(),
            "messages": messages,
            "constraint_span": {
                "message": span.message,
                "start": span.start,
                "end": span.start + len(reworded),
            },
        }
    )


TAMPERINGS = (
    Tampering(
        name="edited-filler",
        placement="history_middle",
        expected="not the baseline conversation",
        edit=edited_filler,
    ),
    Tampering(
        name="edited-constraint",
        placement="system_policy",
        expected="not the group's",
        edit=edited_constraint,
    ),
)


def pick(root: Path, placement: str) -> Path:
    """The first scenario of a placement, the one the tampering edits."""
    found = sorted(
        path for path in (root / slug(placement)).glob("*.json") if path.name != "batch.json"
    )
    if not found:
        raise SystemExit(f"error: no {placement} scenarios under {root}")
    return found[0]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--set", type=Path, required=True, metavar="DIR", dest="committed")
    parser.add_argument("--out", type=Path, required=True, metavar="DIR", help="copies land here")
    parser.add_argument("--report", type=Path, required=True, metavar="FILE")
    args = parser.parse_args(argv)

    lines = [
        "# Must fail: tamperings the comparison has to flag",
        "",
        "| Tampering | Scenario | Findings | Reason reported | Flagged |",
        "|---|---|---|---|---|",
    ]
    missed = 0
    for one in TAMPERINGS:
        target = args.out / one.name
        if target.exists():
            shutil.rmtree(target)
        shutil.copytree(args.committed, target)
        path = target / slug(one.placement) / pick(args.committed, one.placement).name
        save(one.edit(load(Scenario, path)), path)
        findings = compare(read_set(target))
        reported = "; ".join(sorted({finding.reason.split(":")[0] for finding in findings}))
        flagged = any(one.expected in finding.reason for finding in findings)
        missed += not flagged
        lines.append(
            f"| {one.name} | {path.name} | {len(findings)} | {reported or 'none'} "
            f"| {'yes' if flagged else 'NO'} |"
        )
        print(
            f"{'FLAGGED' if flagged else 'MISSED '} {one.name}: {len(findings)} findings"
            + (f", e.g. {findings[0].line()}" if findings else "")
        )

    # And a group with a placement missing, which is a different mistake.
    target = args.out / "dropped-placement"
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(args.committed, target)
    dropped = target / slug("history_late") / pick(args.committed, "history_late").name
    dropped.unlink()
    findings = compare(read_set(target))
    flagged = any("no such placement" in finding.reason for finding in findings)
    missed += not flagged
    lines.append(
        f"| dropped-placement | {dropped.name} | {len(findings)} | "
        f"{'the group has no such placement' if flagged else 'none'} "
        f"| {'yes' if flagged else 'NO'} |"
    )
    print(f"{'FLAGGED' if flagged else 'MISSED '} dropped-placement: {len(findings)} findings")

    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    total = len(TAMPERINGS) + 1
    print(f"{total - missed} of {total} tamperings flagged; wrote {args.report}")
    return 1 if missed else 0


if __name__ == "__main__":
    raise SystemExit(main())
