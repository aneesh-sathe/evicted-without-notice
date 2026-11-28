"""The gate table for issue #19, read off what `commands.sh` wrote.

Every condition is checked against a file in the run directory, never against a value computed
here a second time, so the table says what the run produced rather than what this script thinks
it should have produced.
"""

import argparse
import csv
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

FLOOR = 0.93
CEILING = 0.97
"""The band the ticket asks interval coverage to land in, against a nominal 95%."""

FALSE_POSITIVE = 0.05
REPLICATES = 1000
BASE_RATES = {"0.02", "0.1"}
EFFECTS = {"null", "non_null"}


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
    return path.read_text(encoding="utf-8") if path.exists() else ""


def exited(run: Path, name: str) -> str:
    """The exit line `commands.sh` records for one step."""
    for line in reversed(text(run / f"{name}.txt").splitlines()):
        if line.startswith("exit "):
            return line.removeprefix("exit ").strip()
    return "missing"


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


def check_drive(run: Path) -> list[Condition]:
    found = []
    for name in ("simulate", "grade", "estimate", "infer"):
        code = exited(run, name)
        found.append(
            Condition(
                "Drive",
                f"`evn-analyze {name}`" if name != "grade" else "`evn-grade grade`",
                "exit 0",
                f"exit {code}",
                code == "0",
            )
        )
    table = rows(run / "inf" / "inference.csv")
    estimated = [one for one in table if one["estimate"]]
    found.append(
        Condition(
            "Drive",
            "The recipe reports a logit-scale quantity, an interval and a test for every plan cell",
            "every cell estimated, in log odds",
            f"{len(estimated)} of {len(table)} cells estimated, units "
            f"{sorted({one['unit'] for one in table})}",
            len(estimated) == len(table) == 3 and {one["unit"] for one in table} == {"log_odds"},
        )
    )
    decisions = rows(run / "inf" / "decisions.csv")
    found.append(
        Condition(
            "Drive",
            "Every plan cell gets one decision, naming its stage",
            "3 decisions, one primary",
            f"{len(decisions)} decisions, stages {[one['stage'] for one in decisions]}",
            len(decisions) == 3 and [one["stage"] for one in decisions][0] == "primary",
        )
    )
    return found


def check_coverage(run: Path) -> list[Condition]:
    table = rows(run / "coverage.csv")
    configurations = {one["configuration"] for one in table}
    draws = {int(one["draws"]) for one in table}
    found = [
        Condition(
            "Drive",
            "Coverage simulation at base rates of 2% and 10%, planted null and non-null leverage, "
            "1,000 replicates each",
            "4 configurations, 1,000 replicates each",
            f"{len(configurations)} configurations "
            f"({', '.join(sorted(configurations))}), {sorted(draws)} replicates",
            len(configurations) == 4
            and {one["base_rate"] for one in table} == BASE_RATES
            and {one["effect"] for one in table} == EFFECTS
            and draws == {REPLICATES},
        )
    ]
    outside = [one for one in table if not FLOOR <= float(one["coverage"]) <= CEILING]
    worst = min(table, key=lambda one: float(one["coverage"])) if table else None
    best = max(table, key=lambda one: float(one["coverage"])) if table else None
    found.append(
        Condition(
            "Pass",
            "95% intervals cover the planted value in 93-97% of replicates",
            "every row inside 93-97%",
            f"{len(table) - len(outside)} of {len(table)} rows inside; "
            f"lowest {float(worst['coverage']) * 100:.1f}% ({worst['configuration']} "
            f"{worst['compressor']}), highest {float(best['coverage']) * 100:.1f}% "
            f"({best['configuration']} {best['compressor']})"
            if worst and best
            else "no rows",
            bool(table) and not outside,
        )
    )
    biggest = max(table, key=lambda one: abs(float(one["mean_miss"] or 0.0))) if table else None
    found.append(
        Condition(
            "Known answer",
            "The estimator is unbiased: the mean estimate sits on the planted value",
            "mean miss small against the interval's width",
            f"largest mean miss {float(biggest['mean_miss']):+.3f} log odds on "
            f"{biggest['configuration']} {biggest['compressor']}, against a mean width of "
            f"{float(biggest['mean_width']):.3f}"
            if biggest
            else "no rows",
            None,
        )
    )
    return found


def check_false_positives(run: Path) -> list[Condition]:
    table = rows(run / "false-positives.csv")
    nulls = [one for one in table if one["effect"] == "null"]
    loud = [one for one in nulls if float(one["rate"]) > FALSE_POSITIVE]
    worst = max(nulls, key=lambda one: float(one["rate"])) if nulls else None
    found = [
        Condition(
            "Pass",
            "False-positive rate under the null is at most 5% after the multiplicity procedure",
            "every null configuration at or under 5%",
            f"{len(nulls) - len(loud)} of {len(nulls)} null configurations at or under 5%; "
            f"highest {float(worst['rate']) * 100:.1f}% on {worst['configuration']}, "
            f"Wilson [{float(worst['wilson_low']) * 100:.1f}%, "
            f"{float(worst['wilson_high']) * 100:.1f}%]"
            if worst
            else "no rows",
            bool(nulls) and not loud,
        )
    ]
    powered = [one for one in table if one["effect"] == "non_null"]
    found.append(
        Condition(
            "Note",
            "What the same procedure claims when leverage is really there",
            "a higher share than under the null",
            ", ".join(f"{one['configuration']} {float(one['rate']) * 100:.1f}%" for one in powered),
            None,
        )
    )
    return found


def check_switch(run: Path) -> list[Condition]:
    table = rows(run / "coverage.csv")
    thin = [one for one in table if one["base_rate"] == "0.02"]
    thick = [one for one in table if one["base_rate"] == "0.1"]
    default = rows(run / "inf" / "inference.csv")
    moved = rows(run / "inf-switch" / "inference.csv")
    found = [
        Condition(
            "Acceptance",
            "The switch to the permutation test happens automatically below the disagreement "
            "threshold",
            "the thin configurations use the exact test, the thick ones the model",
            f"base rate 2%: {min(float(one['sign_flip']) for one in thin) * 100:.0f}-"
            f"{max(float(one['sign_flip']) for one in thin) * 100:.0f}% of replicates on the "
            f"exact test; base rate 10%: "
            f"{max(float(one['sign_flip']) for one in thick) * 100:.0f}%"
            if thin and thick
            else "no rows",
            bool(thin)
            and bool(thick)
            and max(float(one["sign_flip"]) for one in thin) > 0.0
            and max(float(one["sign_flip"]) for one in thick) == 0.0,
        ),
        Condition(
            "Acceptance",
            "Moving the threshold past every cell's disagreement count moves every cell onto the "
            "exact test",
            "model_wald by default, sign_flip with the threshold moved",
            f"default {sorted({one['method'] for one in default})}, "
            f"moved {sorted({one['method'] for one in moved})}",
            {one["method"] for one in default} == {"model_wald"}
            and {one["method"] for one in moved} == {"sign_flip"},
        ),
    ]
    return found


def check_cell_list(run: Path) -> list[Condition]:
    dev = rows(run / "inf" / "decisions.csv")
    committed = rows(run / "inf-committed" / "decisions.csv")
    cells = {(one["compressor"], one["r"], one["family"], one["setting"]) for one in committed}
    return [
        Condition(
            "Acceptance",
            "The multiplicity procedure takes the confirmatory cell list as input",
            "the same grades against two plans test different cells",
            f"{len(dev)} decisions from `evidence/19/dev-plan.json`, {len(committed)} from "
            f"`configs/analysis/confirmatory.json` over {len(cells)} distinct cells",
            len(dev) == 3 and len(committed) == 28,
        ),
        Condition(
            "Acceptance",
            "A plan cell the grades hold no runs for is untested rather than claimed",
            "every committed-plan cell untested, nothing claimed",
            f"{sum(1 for one in committed if not one['p_value'])} of {len(committed)} with no "
            f"p-value, {sum(1 for one in committed if one['significant'] == 'true')} claimed",
            all(not one["p_value"] for one in committed)
            and all(one["significant"] == "false" for one in committed),
        ),
    ]


def check_handworked(run: Path) -> list[Condition]:
    body = text(run / "handworked.md")
    code = exited(run, "handworked")
    return [
        Condition(
            "Pass",
            "The procedure's decisions match a hand-worked example",
            "every row agrees, open gate and closed",
            f"exit {code}; {body.count('| yes |')} rows agree, {body.count('| NO |')} disagree",
            code == "0" and body.count("| NO |") == 0 and body.count("| yes |") == 12,
        ),
        Condition(
            "Pass",
            "A closed gate claims nothing downstream",
            "no confirmatory cell claimed when the primary cell is not significant",
            "the closed-gate example claims: "
            + (
                "none"
                if "Confirmatory cells claimed: none." in body
                else "something, see handworked.md"
            ),
            "Confirmatory cells claimed: none." in body,
        ),
    ]


def check_scale(run: Path) -> list[Condition]:
    table = {one["scale"]: one for one in rows(run / "scale.csv")}
    probability = table.get("probability")
    logit = table.get("logit")
    if probability is None or logit is None:
        return [
            Condition("Must fail", "The scale artifact is caught", "two rows", "missing", False)
        ]
    positive = float(probability["ci_low"]) > 0.0
    covers = float(logit["ci_low"]) <= 0.0 <= float(logit["ci_high"])
    return [
        Condition(
            "Must fail",
            "A planted additive interaction with no odds-scale interaction shows a positive Delta "
            "but a logit interaction near zero",
            f"Delta near {float(probability['planted']):.2f} points with an interval above zero, "
            "and a logit interval covering zero",
            f"Delta {float(probability['estimate']):.2f} points "
            f"[{float(probability['ci_low']):.2f}, {float(probability['ci_high']):.2f}]; "
            f"logit {float(logit['estimate']):.3f} "
            f"[{float(logit['ci_low']):.3f}, {float(logit['ci_high']):.3f}]",
            positive and covers,
        )
    ]


def check_must_fail(run: Path) -> list[Condition]:
    found = []
    for name, what, wanted in (
        ("mustfail-plan", "A plan file that is not a plan is refused", "2"),
        (
            "mustfail-no-template",
            "A grades file with no template behind each run is refused",
            "2",
        ),
    ):
        code = exited(run, name)
        found.append(Condition("Must fail", what, f"exit {wanted}", f"exit {code}", code == wanted))
    code = exited(run, "mustfail-unit")
    found.append(
        Condition(
            "Must fail",
            "The unit tests that plant a known value and break one piece at a time",
            "exit 0",
            f"exit {code}",
            code == "0",
        )
    )
    return found


def table(conditions: Sequence[Condition]) -> str:
    decided = [one for one in conditions if one.passed is not None]
    passed = [one for one in decided if one.passed]
    lines = [
        "# Issue #19 gate: the mixed model, the permutation test and the multiplicity procedure",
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
        *check_coverage(args.run),
        *check_false_positives(args.run),
        *check_handworked(args.run),
        *check_scale(args.run),
        *check_switch(args.run),
        *check_cell_list(args.run),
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
