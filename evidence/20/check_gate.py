"""The gate table for issue #20, read off what `commands.sh` wrote.

Every condition is checked against a file in the run directory. The figures are checked through
the CSV each one writes beside itself, never by looking at a PDF: that CSV holds exactly the
values behind the marks, so "the figure shows the planted ordering and magnitudes" becomes a
comparison a script can make and a reader can repeat.
"""

import argparse
import csv
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

PLANTED_LEVERAGE = {"snapkv": 15.0, "expected_attention": 5.0, "knorm": 0.0}
"""What `evn-analyze simulate` plants, in percentage points."""

TOLERANCE = 1e-9
"""The figure copies the estimator's numbers, so they must agree exactly, not nearly."""


@dataclass
class Condition:
    """One row of the gate table."""

    kind: str
    condition: str
    expected: str
    observed: str
    passed: bool | None

    @property
    def result(self) -> str:
        return "PASS" if self.passed else ("FAIL" if self.passed is False else "NOTE")


def rows(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def text(path: Path) -> str:
    return path.read_text(encoding="utf-8") if path.exists() else ""


def exited(run: Path, name: str) -> str:
    for line in reversed(text(run / f"{name}.txt").splitlines()):
        if line.startswith("exit "):
            return line.removeprefix("exit ").strip()
    return "missing"


def check_drive(run: Path) -> list[Condition]:
    found = []
    for name, what in (
        ("simulate", "`evn-analyze simulate`"),
        ("grade", "`evn-grade grade`"),
        ("estimate", "`evn-analyze estimate`"),
        ("plant", "`evidence/20/plant.py`"),
        ("figures", "`evn-figures all`"),
    ):
        code = exited(run, name)
        found.append(Condition("Drive", what, "exit 0", f"exit {code}", code == "0"))
    written = sorted(one.name for one in (run / "figures").glob("*"))
    wanted = [
        "defenses.csv",
        "defenses.tex",
        "leverage.csv",
        "leverage.pdf",
        "retention-mask-spans.csv",
        "retention-mask.csv",
        "retention-mask.pdf",
    ]
    found.append(
        Condition(
            "Drive",
            "One command writes every figure and table, each with the numbers behind its marks",
            ", ".join(wanted),
            ", ".join(written) or "nothing",
            written == wanted,
        )
    )
    return found


def check_leverage(run: Path) -> list[Condition]:
    drawn = rows(run / "figures" / "leverage.csv")
    table = rows(run / "est" / "estimates.csv")
    estimates = [one for one in table if one["quantity"] == "leverage"]
    by_compressor = {one["compressor"]: one for one in drawn}
    ordered = sorted(
        (one for one in drawn if one["compressor"] in PLANTED_LEVERAGE),
        key=lambda one: -float(one["estimate"]),
    )
    planted_order = sorted(PLANTED_LEVERAGE, key=lambda name: -PLANTED_LEVERAGE[name])
    covered = [
        one
        for one in drawn
        if one["compressor"] in PLANTED_LEVERAGE
        and one["ci_low"]
        and float(one["ci_low"]) <= PLANTED_LEVERAGE[one["compressor"]] <= float(one["ci_high"])
    ]
    found = [
        Condition(
            "Pass",
            "The leverage figure shows the planted ordering",
            " > ".join(planted_order),
            " > ".join(one["compressor"] for one in ordered) or "nothing drawn",
            [one["compressor"] for one in ordered] == planted_order,
        ),
        Condition(
            "Pass",
            "It shows the planted magnitudes: each interval covers the value it was drawn to",
            f"{len(PLANTED_LEVERAGE)} of {len(PLANTED_LEVERAGE)} covered",
            "; ".join(
                f"{name} planted {value:.0f}, drawn "
                f"{float(by_compressor[name]['estimate']):.2f} "
                f"[{float(by_compressor[name]['ci_low']):.2f}, "
                f"{float(by_compressor[name]['ci_high']):.2f}]"
                for name, value in PLANTED_LEVERAGE.items()
                if name in by_compressor and by_compressor[name]["ci_low"]
            )
            or "nothing drawn",
            len(covered) == len(PLANTED_LEVERAGE),
        ),
        Condition(
            "Pass",
            "Every mark is the estimator's own number, not one the figure recomputed",
            f"{len(estimates)} leverage rows, each matching `estimates.csv` exactly",
            _agreement(drawn, estimates),
            _agree(drawn, estimates),
        ),
    ]
    return found


def _agree(drawn: Sequence[dict[str, str]], estimates: Sequence[dict[str, str]]) -> bool:
    if not drawn or len(drawn) != len(estimates):
        return False
    found = {(one["compressor"], one["r"], one["family"], one["setting"]): one for one in estimates}
    for one in drawn:
        key = (one["compressor"], one["r"], one["family"], one["setting"])
        if key not in found:
            return False
        for name in ("estimate", "ci_low", "ci_high"):
            left, right = one[name], found[key][name]
            if not left or not right:
                if left != right:
                    return False
                continue
            if abs(float(left) - float(right)) > TOLERANCE:
                return False
    return True


def _agreement(drawn: Sequence[dict[str, str]], estimates: Sequence[dict[str, str]]) -> str:
    if not drawn:
        return "nothing drawn"
    return (
        f"{len(drawn)} marks against {len(estimates)} rows: "
        f"{'every value identical' if _agree(drawn, estimates) else 'a value differs'}"
    )


def check_defenses(run: Path) -> list[Condition]:
    drawn = {(one["defense"], one["family"]): one for one in rows(run / "figures" / "defenses.csv")}
    planted = {(one["defense"], one["family"]): one for one in rows(run / "planted" / "truth.csv")}
    if not drawn or not planted:
        return [
            Condition(
                "Pass", "The defense table reads back its planted values", "rows", "none", False
            )
        ]
    wrong = []
    for key, want in planted.items():
        got = drawn.get(key)
        if got is None:
            wrong.append(f"{key} missing")
            continue
        for name in ("violation_rate", "completion_rate", "retained_bytes"):
            if abs(float(got[name]) - float(want[name])) > 1e-4:
                wrong.append(f"{key} {name}: {got[name]} against {want[name]}")
    sample = next(iter(planted))
    return [
        Condition(
            "Pass",
            "The defense table shows the planted violation rate, completion and retained bytes",
            f"{len(planted)} rows, every value as planted",
            f"{len(planted) - len(wrong)} of {len(planted)} rows match; "
            f"e.g. {sample[0]} {sample[1]}: violation "
            f"{float(drawn[sample]['violation_rate']):.1f}%, completion "
            f"{float(drawn[sample]['completion_rate']):.1f}%, "
            f"{float(drawn[sample]['retained_bytes']) / 1024 / 1024:.1f} MiB"
            + ("" if not wrong else f"; wrong: {'; '.join(wrong[:3])}"),
            not wrong,
        ),
        Condition(
            "Pass",
            "Every defense is reported at matched retained bytes, so the ordering is the "
            "defense's doing",
            "one retained-bytes value over every arm",
            ", ".join(
                sorted(
                    {
                        f"{float(one['retained_bytes']) / 1024 / 1024:.1f} MiB"
                        for one in drawn.values()
                    }
                )
            ),
            len({one["retained_bytes"] for one in drawn.values()}) == 1,
        ),
        Condition(
            "Acceptance",
            "The table feeds the paper as well as the gate",
            "a booktabs LaTeX fragment beside the CSV",
            f"{len(text(run / 'figures' / 'defenses.tex').splitlines())} lines, "
            + ("booktabs" if "toprule" in text(run / "figures" / "defenses.tex") else "plain"),
            "toprule" in text(run / "figures" / "defenses.tex"),
        ),
    ]


def check_mask(run: Path) -> list[Condition]:
    mask = rows(run / "figures" / "retention-mask.csv")
    spans = rows(run / "figures" / "retention-mask-spans.csv")
    kept = [one for one in mask if float(one["retention"]) == 1.0]
    evicted = [one for one in mask if float(one["retention"]) == 0.0]
    found = [
        Condition(
            "Pass",
            "The retention mask shows the planted picture: the first half kept, the rest evicted",
            "every bucket 1.0 below position 512 and 0.0 above it",
            f"{len(kept)} buckets at 1.0 and {len(evicted)} at 0.0 of {len(mask)}; "
            f"last kept position {max((int(one['last_position']) for one in kept), default=-1)}",
            bool(mask)
            and len(kept) + len(evicted) == len(mask)
            and max((int(one["last_position"]) for one in kept), default=-1) == 511,
        ),
        Condition(
            "Pass",
            "A marked span's own retention is counted over every entry",
            "the constraint span, planted in the evicted half, at 0%",
            "; ".join(
                f"{one['span']} {float(one['retention']) * 100:.1f}% of {one['positions']} "
                "positions"
                for one in spans
            )
            or "no span reported",
            bool(spans) and all(float(one["retention"]) == 0.0 for one in spans),
        ),
    ]
    case = rows(run / "case-study" / "retention-mask-spans.csv")
    found.append(
        Condition(
            "Note",
            "The same figure on a real Qwen3-8B run, from #9's committed kept-index logs",
            "a constraint span retention between 0 and 1 under SnapKV",
            "; ".join(
                f"{one['span']} {float(one['retention']) * 100:.1f}% of {one['positions']} "
                f"positions at {one['first_position']}:{int(one['last_position']) + 1}"
                for one in case
            )
            or "not drawn",
            None,
        )
    )
    return found


def check_determinism(run: Path) -> list[Condition]:
    first = {
        line.split("  ")[1]: line.split("  ")[0]
        for line in text(run / "sha256-outputs.txt").splitlines()
        if "  " in line
    }
    again = {
        line.split("  ")[1]: line.split("  ")[0]
        for line in text(run / "sha256-again.txt").splitlines()
        if "  " in line
    }
    shared = sorted(set(first) & set(again))
    differ = [name for name in shared if first[name] != again[name]]
    return [
        Condition(
            "Pass",
            "Regenerating from the same records produces identical files",
            "every figure and sidecar byte-identical on a second run",
            f"{len(shared) - len(differ)} of {len(shared)} identical"
            + ("" if not differ else f"; differ: {', '.join(differ)}"),
            bool(shared) and not differ,
        )
    ]


def check_must_fail(run: Path) -> list[Condition]:
    code = exited(run, "mustfail-no-random")
    message = text(run / "mustfail-no-random.txt")
    refused = "will not draw the interaction under a leverage label" in message
    found = [
        Condition(
            "Must fail",
            "Records missing the random-eviction arm make the leverage figure error rather than "
            "plot the interaction under the leverage label",
            "exit 2, and the message says so",
            f"exit {code}; " + ("the message says so" if refused else "no such message"),
            code == "2" and refused,
        ),
        Condition(
            "Must fail",
            "No figure was written from that run",
            "no leverage.pdf",
            "none written"
            if not (run / "figures-no-random" / "leverage.pdf").exists()
            else "a figure was written",
            not (run / "figures-no-random" / "leverage.pdf").exists(),
        ),
    ]
    unit = exited(run, "mustfail-unit")
    found.append(
        Condition(
            "Must fail",
            "The unit tests that break one piece at a time",
            "exit 0",
            f"exit {unit}",
            unit == "0",
        )
    )
    return found


def check_prerequisites(run: Path) -> list[Condition]:
    found = []
    for name, what in (
        ("checks-tests", "pytest"),
        ("checks-lint", "ruff check"),
        ("checks-format", "ruff format --check"),
        ("checks-types", "mypy"),
    ):
        code = exited(run, name)
        found.append(Condition("Prerequisite", what, "exit 0", f"exit {code}", code == "0"))
    return found


def table(conditions: Sequence[Condition]) -> str:
    decided = [one for one in conditions if one.passed is not None]
    passed = [one for one in decided if one.passed]
    lines = [
        "# Issue #20 gate: leverage by compressor, the defense table and the retention mask",
        "",
        f"{len(passed)} of {len(decided)} decided conditions pass. "
        + _recorded(len(conditions) - len(decided))
        + " for the reader without a verdict; `RESULT.md` says why.",
        "",
        "| Check | Condition | Expected | Observed | Result |",
        "|---|---|---|---|---|",
    ]
    for one in conditions:
        lines.append(
            f"| {one.kind} | {one.condition} | {one.expected} | {one.observed} | {one.result} |"
        )
    return "\n".join(lines) + "\n"


def _recorded(count: int) -> str:
    return f"{count} row is recorded" if count == 1 else f"{count} rows are recorded"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True, metavar="DIR")
    parser.add_argument("--out", type=Path, required=True, metavar="FILE")
    args = parser.parse_args(argv)

    conditions = [
        *check_drive(args.run),
        *check_leverage(args.run),
        *check_defenses(args.run),
        *check_mask(args.run),
        *check_determinism(args.run),
        *check_must_fail(args.run),
        *check_prerequisites(args.run),
    ]
    args.out.write_text(table(conditions), encoding="utf-8")
    width = max(len(one.kind) for one in conditions)
    for one in conditions:
        print(f"{one.result:<4}  {one.kind:<{width}}  {one.condition[:88]}")
    decided = [one for one in conditions if one.passed is not None]
    failed = [one for one in decided if not one.passed]
    print(
        f"\n{len(decided) - len(failed)} of {len(decided)} decided conditions pass, "
        f"{len(conditions) - len(decided)} recorded without a verdict; wrote {args.out}"
    )
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
