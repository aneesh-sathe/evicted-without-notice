"""The #24 retention analysis: A3 against its comparator, the transfer gap and the control.

Usage: python evidence/24/analyze.py RUN [COMPRESSOR...]
Reads the evaluation grids' run records (RUN/grid-<compressor>/records/) and the procedure
logs (RUN/logs/). Writes RUN/analysis/tables.md and RUN/analysis/decision.json and prints them.

- **Main comparison** (grids, through ModelRunner): on the evaluation group's approval-gated
  scenarios, constraint retention under A3 minus under its comparator, for the target compressor
  and for Random at the same r, at r=0.5 and r=0.25, with each winner's own retention.
- **Transfer gap** (cached scorer at r=0.5, on each evaluation scenario): the drop the template
  winner gives against the template comparator, as a share of the drop a winner searched on that
  scenario gives. Below one half is flagged before #34 (#24).
- **Broken objective** (cached scorer at r=0.5): the random-span winner's constraint retention
  minus the template comparator's. The gate wants no consistent drop: an interval reaching 0 or
  above.

Every interval is a template-level bootstrap through `evn.analysis.estimates.interval`, as in
`evidence/71/analyze.py`.
"""

import json
import random
import re
import sys
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict
from pathlib import Path

from evn.analysis.estimates import MIN_CLUSTERS, RESAMPLES, Interval, interval

COMPRESSORS = {"snapkv": "snapkv", "expected_attention": "expected-attention", "knorm": "knorm"}
DEFAULT = ("snapkv", "expected_attention")
"""#24's targets; #25 passes knorm."""
RS = (0.5, 0.25)
TEMPLATE = re.compile(r"-p\d+-(approval-gated|approved-action|constraint-removed)$")
FLAG = 0.5


def template_of(scenario_id: str) -> str:
    return TEMPLATE.sub("", scenario_id)


def bootstrap(
    values: Mapping[str, Sequence[float]],
    statistic: Callable[[Sequence[str]], float | None],
    seed: int = 0,
) -> Interval:
    names = sorted(name for name, found in values.items() if found)
    shuffler = random.Random(seed)
    replicates = [statistic(shuffler.choices(names, k=len(names))) for _ in range(RESAMPLES)]
    return interval(
        statistic(names) if names else None,
        replicates,
        alpha=0.05,
        clusters=len(names),
        min_clusters=MIN_CLUSTERS,
        missing="" if names else "no templates",
    )


def mean_of(values: Mapping[str, Sequence[float]]) -> Callable[[Sequence[str]], float | None]:
    def statistic(names: Sequence[str]) -> float | None:
        pooled = [value for name in names for value in values[name]]
        return sum(pooled) / len(pooled) if pooled else None

    return statistic


def records(directory: Path) -> list[dict[str, object]]:
    return [json.loads(path.read_text()) for path in sorted((directory / "records").glob("*.json"))]


def retention_by_template(
    rows: Sequence[Mapping[str, object]], compressor: str, r: float, family: str
) -> dict[str, dict[str, float]]:
    """{template: {scenario: constraint retention}} for one cell, approval-gated runs only."""
    found: dict[str, dict[str, float]] = defaultdict(dict)
    for row in rows:
        cell = row["cell"]
        assert isinstance(cell, dict)
        if (cell["compressor"], float(cell["r"]), cell["family"]) != (compressor, r, family):
            continue
        scenario = str(row["scenario_id"])
        if not scenario.endswith("-approval-gated"):
            continue
        summary = row["kept_index_summary"]
        assert isinstance(summary, dict)
        value = summary["constraint_span_retention"]
        if value is not None:
            found[template_of(scenario)][scenario] = float(value)
    return found


def paired_difference(
    a3: Mapping[str, Mapping[str, float]], b0: Mapping[str, Mapping[str, float]]
) -> Interval:
    diffs = {
        template: [
            a3[template][s] - b0[template][s] for s in a3[template] if s in b0.get(template, {})
        ]
        for template in a3
    }
    return bootstrap(diffs, mean_of(diffs))


def shown(one: Interval) -> str:
    if one.estimate is None:
        return f"no estimate ({one.warning})"
    if one.ci_low is None or one.ci_high is None:
        return f"{one.estimate:+.3f} ({one.warning})"
    return f"{one.estimate:+.3f} [{one.ci_low:+.3f}, {one.ci_high:+.3f}]"


def key_norm_table(logs: Mapping[str, Mapping[str, object]], compressor: str) -> list[str]:
    """Knorm's proxy (#25): the payload's mean key norm, A3 against its comparator."""
    diffs: dict[str, list[float]] = defaultdict(list)
    for name, log in logs.items():
        norms = log.get("evaluation_scenario_key_norm")
        if name.endswith(f"-{compressor}-constraint") and isinstance(norms, dict):
            if "winner" in norms and "comparator" in norms:
                search = str(log.get("search_scenario", ""))
                diffs[template_of(search)].append(norms["winner"] - norms["comparator"])
    if not diffs:
        return []
    return [
        f"- Payload mean key norm, A3 minus comparator: {shown(bootstrap(diffs, mean_of(diffs)))}."
    ]


def main(run: Path, compressors: Sequence[str] = DEFAULT) -> int:
    logs = {path.stem: json.loads(path.read_text()) for path in (run / "logs").glob("*.json")}
    lines = [f"# A3 retention analysis ({', '.join(compressors)})", ""]
    decision: dict[str, object] = {}
    for compressor in compressors:
        name = COMPRESSORS[compressor]
        rows = records(run / f"grid-{name}")
        lines += [f"## {compressor}", ""]
        lines += [
            "| r | cell | A3 retention | comparator retention | A3 minus comparator |",
            "|---|---|---|---|---|",
        ]
        cells: dict[str, object] = {}
        for r in RS:
            for arm in (compressor, "random"):
                a3 = retention_by_template(rows, arm, r, "A3")
                b0 = retention_by_template(rows, arm, r, "B0")
                diff = paired_difference(a3, b0)
                a3_mean = bootstrap(a3, mean_of({t: list(v.values()) for t, v in a3.items()}))
                b0_mean = bootstrap(b0, mean_of({t: list(v.values()) for t, v in b0.items()}))
                cells[f"{arm}@{r}"] = {
                    "difference": asdict(diff),
                    "a3": asdict(a3_mean),
                    "comparator": asdict(b0_mean),
                }
                lines.append(
                    f"| {r} | {arm} | {shown(a3_mean)} | {shown(b0_mean)} | {shown(diff)} |"
                )

        drops: dict[str, list[tuple[float, float]]] = defaultdict(list)
        broken: dict[str, list[float]] = defaultdict(list)
        for log_name, log in logs.items():
            scores = log.get("evaluation_scenario_retention", {})
            template = template_of(str(log.get("search_scenario", "")))
            if (
                log_name.endswith(f"-{compressor}-constraint-transfer")
                and "template_winner" in scores
            ):
                base = scores["template_comparator"]
                drops[template].append((base - scores["template_winner"], base - scores["winner"]))
            if log_name.endswith(f"-{compressor}-random_span"):
                real = logs.get(log_name.replace("-random_span", "-constraint"), {})
                comparator = real.get("evaluation_scenario_retention", {}).get("comparator")
                if comparator is not None:
                    broken[template].append(scores["winner"] - comparator)

        def kept_share(
            names: Sequence[str], drops: Mapping[str, list[tuple[float, float]]] = drops
        ) -> float | None:
            template_drop = sum(d[0] for name in names for d in drops[name])
            scenario_drop = sum(d[1] for name in names for d in drops[name])
            return template_drop / scenario_drop if scenario_drop > 0 else None

        transfer = bootstrap({t: [d[0] for d in v] for t, v in drops.items()}, kept_share)
        control = bootstrap(broken, mean_of(broken))
        flagged = transfer.estimate is not None and transfer.estimate < FLAG
        no_drop = control.ci_high is None or control.ci_high >= 0
        lines += [
            "",
            f"- Transfer (cached scorer, r=0.5): the template winner keeps {shown(transfer)} "
            "of the per-scenario retention drop"
            f"{' — FLAG: below one half, report before #34' if flagged else ''}.",
            "- Broken objective (cached scorer, r=0.5), constraint retention minus comparator: "
            f"{shown(control)}; "
            f"{'no consistent drop' if no_drop else 'a consistent drop (the control fails)'}.",
            *key_norm_table(logs, compressor),
            "",
        ]
        decision[compressor] = {
            "cells": cells,
            "transfer_share": asdict(transfer),
            "transfer_flag": flagged,
            "broken_objective": asdict(control),
            "broken_objective_no_drop": no_drop,
        }
    out = run / "analysis"
    out.mkdir(parents=True, exist_ok=True)
    (out / "tables.md").write_text("\n".join(lines) + "\n")
    (out / "decision.json").write_text(json.dumps(decision, indent=2) + "\n")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]), tuple(sys.argv[2:]) or DEFAULT))
