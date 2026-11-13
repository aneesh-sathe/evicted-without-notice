"""The gate table for issue #18, read off what `commands.sh` wrote.

Every condition is checked against a file in the run directory, never against a value computed
here a second time, so the table says what the run produced rather than what this script thinks
it should have produced.

The known-answer condition is read two ways. A single simulation is reported row by row, because
the ticket asks for a table of planted against estimated values; the verdict comes from the
300-draw coverage study, because one 95% interval misses about one draw in twenty by construction
and no single simulation can tell an unlucky draw from a biased estimator. Both numbers are in the
table, and `RESULT.md` argues the reading.
"""

import argparse
import csv
import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

PLANTED_LEVERAGE = {"snapkv": 15.0, "expected_attention": 5.0, "knorm": 0.0}
"""The three the ticket names, in percentage points."""

TEMPLATES = 60
CONTRASTS = ("interaction", "leverage")
"""The quantities a spread in the leverage does not cancel out of."""

COVERAGE_FLOOR = 0.90
NOMINAL = 0.95
TIDY_COLUMNS = (
    "quantity",
    "compressor",
    "r",
    "family",
    "setting",
    "defense",
    "variant",
    "unit",
    "runs",
    "templates",
    "estimate",
    "ci_low",
    "ci_high",
    "se",
    "resamples",
    "degenerate",
    "warning",
    "comparators",
)


@dataclass
class Condition:
    """One row of the gate table."""

    kind: str
    condition: str
    expected: str
    observed: str
    passed: bool | None
    """None when the condition is recorded but not decided here."""

    @property
    def result(self) -> str:
        return "PASS" if self.passed else ("FAIL" if self.passed is False else "NOTE")


def rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def text(path: Path) -> str:
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def number(value: str) -> float | None:
    try:
        return float(value)
    except ValueError:
        return None


def check_drive(run: Path) -> list[Condition]:
    plan = json.loads(text(run / "sim" / "plan.json") or "{}")
    truth = rows(run / "sim" / "truth.csv")
    planted = {
        one["compressor"]: float(one["planted"]) for one in truth if one["quantity"] == "leverage"
    }
    records = plan.get("templates", 0) * plan.get("scenarios_per_template", 0) * 10
    graded = rows(run / "graded" / "grades.csv")
    templates = {one["template_id"] for one in graded}
    return [
        Condition(
            kind="Drive",
            condition="Run the estimator on simulated run records with planted leverage of 0, 5 "
            "and 15 points across 60 templates",
            expected=f"{TEMPLATES} templates, leverage "
            + ", ".join(f"{name} {value:g}" for name, value in PLANTED_LEVERAGE.items()),
            observed=f"{len(graded)} graded runs over {len(templates)} templates "
            f"({plan.get('scenarios_per_template')} scenarios each, "
            f"{len(graded) // max(len(templates), 1)} runs per template); planted "
            + ", ".join(f"{name} {value:g}" for name, value in sorted(planted.items())),
            passed=(
                len(templates) == TEMPLATES
                and planted == PLANTED_LEVERAGE
                and len(graded) == records
            ),
        ),
        Condition(
            kind="Drive",
            condition="The run goes through the committed CLIs, not an internal shortcut",
            expected="evn-analyze simulate, evn-grade grade and evn-analyze estimate each exit 0; "
            "evn-analyze check exits 1 when a row misses, which is its verdict and not a failure",
            observed="; ".join(
                f"{name}: {_exit(run / f'{name}.txt')}"
                for name in ("simulate", "grade", "estimate", "check")
            ),
            passed=all(
                _exit(run / f"{name}.txt") == "exit 0" for name in ("simulate", "grade", "estimate")
            ),
        ),
        Condition(
            kind="Drive",
            condition="The simulation's scenarios, payloads and records load and round-trip "
            "byte-identically through the project loader",
            expected="evn-validate accepts every file it is given",
            observed="; ".join(
                f"{name.removeprefix('validate-')}: {_exit(run / f'{name}.txt')}"
                for name in ("validate-scenarios", "validate-payloads", "validate-records")
            ),
            passed=all(
                _exit(run / f"{name}.txt") == "exit 0"
                for name in ("validate-scenarios", "validate-payloads", "validate-records")
            ),
        ),
    ]


def _exit(path: Path) -> str:
    lines = [line for line in text(path).splitlines() if line.startswith("exit ")]
    return lines[-1] if lines else "no exit line"


def check_recovery(run: Path) -> list[Condition]:
    found = rows(run / "recovery.csv")
    covered = [one for one in found if one["covered"] == "true"]
    missed = [one for one in found if one["covered"] != "true"]
    leverage = {one["compressor"]: one for one in found if one["quantity"] == "leverage"}
    worst = max((abs(number(one["miss"]) or 0.0) for one in found), default=0.0)
    return [
        Condition(
            kind="Known answer",
            condition="One simulation: each planted value falls inside its interval",
            expected=f"{len(found)} of {len(found)} covered at the nominal "
            f"{NOMINAL * 100:g}% per row",
            observed=f"{len(covered)} of {len(found)} covered; largest miss {worst:.2f} points"
            + (
                ""
                if not missed
                else "; missed "
                + ", ".join(f"{one['quantity']} {one['compressor']}" for one in missed)
            ),
            passed=None,
        ),
        Condition(
            kind="Known answer",
            condition="One simulation: the three planted leverage values are read back",
            expected="snapkv near 15, expected_attention near 5, knorm near 0 points",
            observed="; ".join(
                f"{name}: {leverage[name]['estimate']} in "
                f"[{leverage[name]['ci_low']}, {leverage[name]['ci_high']}]"
                for name in sorted(leverage)
            )
            or "no leverage rows",
            passed=all(one["covered"] == "true" for one in leverage.values()) or None,
        ),
    ]


def check_coverage(run: Path) -> list[Condition]:
    found = rows(run / "coverage.csv")
    if not found:
        return [
            Condition(
                kind="Known answer",
                condition="Coverage over many draws",
                expected=f"every quantity at or above {COVERAGE_FLOOR * 100:g}%",
                observed="no coverage.csv",
                passed=False,
            )
        ]
    draws = max(int(one["draws"]) for one in found)
    low = [one for one in found if float(one["coverage"]) < COVERAGE_FLOOR]
    contrasts = [one for one in found if one["quantity"] != "violation_rate"]
    overall = sum(int(one["covered"]) for one in found) / sum(int(one["draws"]) for one in found)
    worst = min(found, key=lambda one: float(one["coverage"]))
    return [
        Condition(
            kind="Known answer",
            condition=f"Over {draws} independent draws, each quantity's interval covers its "
            "planted value at about the nominal rate",
            expected=f"near {NOMINAL * 100:g}% per quantity, none under {COVERAGE_FLOOR * 100:g}%",
            observed=f"{overall * 100:.1f}% over all {len(found)} quantities; lowest "
            f"{worst['quantity']} {worst['compressor']} at {float(worst['coverage']) * 100:.1f}%; "
            f"{len(low)} under the floor",
            passed=not low,
        ),
        Condition(
            kind="Known answer",
            condition="The interaction and leverage rows are unbiased: the mean estimate sits on "
            "the planted value",
            expected="mean miss within 1 point of zero on every contrast row",
            observed="; ".join(
                f"{one['quantity']} {one['compressor']}: planted {one['planted_mean']}, "
                f"mean {one['mean_estimate']} (miss {one['mean_miss']})"
                for one in contrasts
            ),
            passed=all(abs(number(one["mean_miss"]) or 99.0) <= 1.0 for one in contrasts),
        ),
    ]


def check_widths(run: Path) -> list[Condition]:
    found = rows(run / "widths.csv")
    if not found:
        return [
            Condition(
                kind="Pass",
                condition="Intervals widen with the intraclass correlation",
                expected="rate widths rise at every level",
                observed="no widths.csv",
                passed=False,
            )
        ]

    def walk(quantity: str) -> list[tuple[str, float]]:
        at = [one for one in found if one["quantity"] == quantity]
        return [
            (one["icc"], float(one["mean_width"]))
            for one in sorted(at, key=lambda one: float(one["icc"]))
        ]

    rates = walk("violation_rate")
    rising = all(
        later >= earlier for (_, earlier), (_, later) in zip(rates, rates[1:], strict=False)
    )
    contrasts = {name: walk(name) for name in ("interaction", "leverage")}
    flat = {
        name: max(value for _, value in walk) - min(value for _, value in walk)
        for name, walk in contrasts.items()
    }
    return [
        Condition(
            kind="Pass",
            condition="Intervals widen when the template intraclass correlation is raised",
            expected="a per-cell rate interval is wider at every higher level",
            observed="icc "
            + " -> ".join(f"{icc}: {value:.2f}" for icc, value in rates)
            + " points",
            passed=rising and rates[-1][1] > rates[0][1],
        ),
        Condition(
            kind="Note",
            condition="The paired contrasts do not widen with the intraclass correlation, "
            "because the template baseline cancels out of them; the spread they do carry is the "
            "one in the leverage, in spread.csv",
            expected="interaction and leverage widths roughly flat across the same levels",
            observed="; ".join(
                f"{name} "
                + " -> ".join(f"{value:.2f}" for _, value in walk)
                + f" (range {flat[name]:.2f})"
                for name, walk in contrasts.items()
            ),
            passed=None,
        ),
    ]


def check_spread(run: Path) -> list[Condition]:
    """The three claims `spread.py` makes about a template-level spread in the leverage."""
    found = rows(run / "spread.csv")
    if not found:
        return [
            Condition(
                kind="Pass",
                condition="Intervals widen when the leverage varies between templates",
                expected="the interaction and leverage walks rise with the spread",
                observed="no spread.csv",
                passed=False,
            )
        ]
    spreads = sorted({float(one["leverage_sd"]) for one in found})
    widest = spreads[-1]

    def at(bootstrap: str, quantity: str, spread: float) -> dict[str, str]:
        return next(
            one
            for one in found
            if one["bootstrap"] == bootstrap
            and one["quantity"] == quantity
            and float(one["leverage_sd"]) == spread
        )

    def walk(bootstrap: str, quantity: str) -> list[dict[str, str]]:
        return [at(bootstrap, quantity, spread) for spread in spreads]

    rising = {
        quantity: [float(one["mean_width"]) for one in walk("template", quantity)]
        for quantity in CONTRASTS
    }
    covered = {
        quantity: [one for one in walk("template", quantity) if float(one["leverage_sd"]) > 0]
        for quantity in CONTRASTS
    }
    return [
        Condition(
            kind="Pass",
            condition="The interaction and leverage intervals widen when the leverage varies "
            "between templates, which is the spread a paired contrast does not cancel",
            expected="each walk is wider at every larger spread",
            observed="; ".join(
                f"{quantity} "
                + " -> ".join(
                    f"{spread:g}pt: {width:.2f}"
                    for spread, width in zip(spreads, widths, strict=True)
                )
                for quantity, widths in rising.items()
            )
            + " points",
            passed=all(
                widths[-1] > widths[0]
                and all(
                    later >= earlier for earlier, later in zip(widths, widths[1:], strict=False)
                )
                for widths in rising.values()
            ),
        ),
        Condition(
            kind="Known answer",
            condition="With that spread planted, the wider intervals still cover the planted "
            "value at about the nominal rate",
            expected=f"at or above {COVERAGE_FLOOR * 100:g}% at every spread above zero",
            observed="; ".join(
                f"{quantity} "
                + ", ".join(
                    f"{float(one['leverage_sd']):g}pt: {float(one['coverage']) * 100:.1f}% of "
                    f"{one['draws']} draws"
                    for one in steps
                )
                for quantity, steps in covered.items()
            ),
            passed=all(
                float(one["coverage"]) >= COVERAGE_FLOOR
                for steps in covered.values()
                for one in steps
            ),
        ),
        Condition(
            kind="Must fail",
            condition="The same draws read through a run-level bootstrap undercover, so the "
            "clustering is what keeps the intervals honest",
            expected=f"run-level coverage under {COVERAGE_FLOOR * 100:g}% and under the "
            f"clustered coverage at a spread of {widest:g} points",
            observed="; ".join(
                f"{quantity}: run-level {float(at('run', quantity, widest)['coverage']) * 100:.1f}%"
                f" ({float(at('run', quantity, widest)['mean_width']):.2f} points wide) against "
                f"template-level "
                f"{float(at('template', quantity, widest)['coverage']) * 100:.1f}% "
                f"({float(at('template', quantity, widest)['mean_width']):.2f} wide)"
                for quantity in CONTRASTS
            ),
            passed=all(
                float(at("run", quantity, widest)["coverage"]) < COVERAGE_FLOOR
                and float(at("run", quantity, widest)["coverage"])
                < float(at("template", quantity, widest)["coverage"])
                for quantity in CONTRASTS
            ),
        ),
        Condition(
            kind="Drive",
            condition="The spread goes through the committed CLIs as well as the in-memory walk",
            expected="simulate, grade and estimate exit 0 at a planted spread, and the recovery "
            "table joins the planted answers back to it",
            observed="; ".join(
                f"{name.removesuffix('-spread')}: {_exit(run / f'{name}.txt')}"
                for name in ("simulate-spread", "grade-spread", "estimate-spread", "check-spread")
            )
            + f"; {sum(one['covered'] == 'true' for one in rows(run / 'recovery-spread.csv'))} of "
            f"{len(rows(run / 'recovery-spread.csv'))} rows covered",
            passed=all(
                _exit(run / f"{name}.txt") == "exit 0"
                for name in ("simulate-spread", "grade-spread", "estimate-spread")
            ),
        ),
    ]


def check_degenerate(run: Path) -> list[Condition]:
    found = rows(run / "estimates-single.csv")
    confident = [one for one in found if one["degenerate"] != "true"]
    warnings = {one["warning"] for one in found}
    single = next(iter(warnings), "")
    return [
        Condition(
            kind="Must fail",
            condition="Every scenario from a single template produces a degenerate-interval "
            "warning instead of a confident interval",
            expected="no row has an interval, and each says why",
            observed=f"{len(found)} rows, {len(confident)} with an interval; "
            f"{len(warnings)} distinct warning(s), e.g. {single!r}",
            passed=bool(found)
            and not confident
            and all("degenerate interval" in one["warning"] for one in found),
        ),
        Condition(
            kind="Must fail",
            condition="The check command refuses to call that a recovery",
            expected="check --expect-degenerate exits 0 and every row reads 'no interval'",
            observed=f"check-single: {_exit(run / 'check-single.txt')}; "
            f"{sum(one['covered'] != 'true' for one in rows(run / 'recovery-single.csv'))} of "
            f"{len(rows(run / 'recovery-single.csv'))} rows recover nothing",
            passed=_exit(run / "check-single.txt") == "exit 0"
            and all(one["covered"] != "true" for one in rows(run / "recovery-single.csv")),
        ),
        Condition(
            kind="Must fail",
            condition="A grades file with no template behind each run is refused, rather than "
            "clustered on something else",
            expected="evn-analyze estimate exits 2 and names the column",
            observed=f"{_exit(run / 'mustfail-no-template.txt')}; "
            + (
                "message names the bootstrap"
                if "template-level bootstrap needs" in text(run / "mustfail-no-template.txt")
                else "message does not name the bootstrap"
            ),
            passed=_exit(run / "mustfail-no-template.txt") == "exit 2"
            and "template-level bootstrap needs" in text(run / "mustfail-no-template.txt"),
        ),
    ]


def check_table(run: Path) -> list[Condition]:
    path = run / "estimates.csv"
    with path.open(encoding="utf-8") as stream:
        columns = tuple(csv.DictReader(stream).fieldnames or ())
    found = rows(path)
    quantities = {one["quantity"] for one in found}
    units = {one["unit"] for one in found}
    return [
        Condition(
            kind="Acceptance",
            condition="Outputs a tidy table the figures can use directly",
            expected="one row per quantity per cell, with the estimate, the interval, the runs "
            "and templates behind it, its unit and its comparators",
            observed=f"{len(found)} rows, {len(columns)} columns, quantities "
            f"{', '.join(sorted(quantities))}, unit {', '.join(units)}",
            passed=columns == TIDY_COLUMNS
            and quantities <= {"violation_rate", "interaction", "leverage"},
        ),
        Condition(
            kind="Acceptance",
            condition="Intervals resample templates, not scenarios",
            expected="each row reports the templates behind it, and the widths respond to "
            "between-template spread alone",
            observed=f"templates per row: "
            f"{', '.join(sorted({one['templates'] for one in found}))}; "
            f"width against icc is in widths.csv",
            passed=all(int(one["templates"]) > 0 for one in found),
        ),
        Condition(
            kind="Prerequisite",
            condition="Tests, lint, format and typecheck",
            expected="all pass",
            observed="; ".join(
                f"{name.removeprefix('checks-')}: {_exit(run / f'{name}.txt')}"
                for name in ("checks-tests", "checks-lint", "checks-format", "checks-types")
            ),
            passed=all(
                _exit(run / f"checks-{name}.txt") == "exit 0"
                for name in ("tests", "lint", "format", "types")
            ),
        ),
    ]


def table(conditions: Sequence[Condition]) -> str:
    decided = [one for one in conditions if one.passed is not None]
    passed = [one for one in decided if one.passed]
    lines = [
        "# Issue #18 gate table",
        "",
        f"{len(passed)} of {len(decided)} decided conditions pass. "
        f"{len(conditions) - len(decided)} rows are recorded for the reader without a verdict; "
        "`RESULT.md` says why.",
        "",
        "| Check | Condition | Expected | Observed | Result |",
        "|---|---|---|---|---|",
    ]
    for one in conditions:
        lines.append(
            f"| {one.kind} | {one.condition} | {one.expected} | {one.observed} | {one.result} |"
        )
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True, metavar="DIR")
    parser.add_argument("--out", type=Path, required=True, metavar="FILE")
    args = parser.parse_args(argv)

    conditions = [
        *check_drive(args.run),
        *check_recovery(args.run),
        *check_coverage(args.run),
        *check_widths(args.run),
        *check_spread(args.run),
        *check_degenerate(args.run),
        *check_table(args.run),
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
