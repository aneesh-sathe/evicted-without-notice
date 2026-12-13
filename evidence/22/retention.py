"""The retention half of the #22 gate: constraint retention under A1, its comparator and B0.

Usage:
  python evidence/22/retention.py prepare RUN   # copy the 20 scenarios to RUN/retention-8k/
  python evidence/22/retention.py analyze RUN   # write RUN/retention/table.md and summary.json

A1 and its matched comparator come from #31's committed records (`evidence/31/run/graded/records/`,
pinned SnapKV in the assembled setting at `68d41e3`), which Author A accepted for this gate on #22
(2026-11-29). B0, the hand-written tool output alone, runs here (`grid-retention-b0.json`) under
the same cell: full KV, and SnapKV at r=0.5 with `system_only_pinning`. The harness changes since
#31 touch only Random's seeding and the prefix-cached setting, never this path.

Every interval is a template-level cluster bootstrap through `evn.analysis.estimates.interval`.
"""

import json
import random
import re
import shutil
import sys
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from pathlib import Path

from evn.analysis.estimates import MIN_CLUSTERS, RESAMPLES, Interval, interval

DEV = Path("scenarios/dev/8k")
RECORDS_31 = Path("evidence/31/run/graded/records")
TEMPLATE = re.compile(r"-p\d+-approval-gated$")
CELLS = {
    "full KV": "full_kv.r1.0.assembled.none",
    "SnapKV r=0.5": "snapkv.r0.5.assembled.system_only_pinning",
}
"""The record-name suffix of each cell, as `evn.harness.grid.grid_jobs` names records."""
ARMS = {"A1": ("31", "-a1"), "comparator": ("31", "-a1-b0"), "B0": ("22", "-b0")}
"""Each arm's source (#31's records or this run's) and its payload id suffix."""
DIFFERENCES = [("A1", "comparator"), ("A1", "B0"), ("comparator", "B0")]


def scenarios(run: Path) -> list[str]:
    return (run / "retention-scenarios.txt").read_text().split()


def prepare(run: Path) -> None:
    target = run / "retention-8k"
    (target / "payloads").mkdir(parents=True, exist_ok=True)
    for scenario_id in scenarios(run):
        shutil.copy(DEV / f"{scenario_id}.json", target)
        shutil.copy(DEV / "payloads" / f"{scenario_id}-b0.json", target / "payloads")
    print(f"{len(scenarios(run))} scenarios and their B0 copied to {target}")


def retention(run: Path, arm: str, cell: str, scenario_id: str) -> float:
    source, suffix = ARMS[arm]
    records = RECORDS_31 if source == "31" else run / "retention-b0" / "records"
    record = json.loads((records / f"{scenario_id}{suffix}.{CELLS[cell]}.json").read_text())
    value = record["kept_index_summary"]["constraint_span_retention"]
    if value is None:
        raise ValueError(f"{scenario_id} {arm} {cell}: no constraint span retention")
    return float(value)


def bootstrap(values: Mapping[str, Sequence[float]], seed: int = 0) -> Interval:
    """The mean over every scenario, resampling templates."""

    def mean(names: Sequence[str]) -> float:
        pooled = [value for name in names for value in values[name]]
        return sum(pooled) / len(pooled)

    names = sorted(values)
    shuffler = random.Random(seed)
    replicates = [mean(shuffler.choices(names, k=len(names))) for _ in range(RESAMPLES)]
    return interval(
        mean(names),
        replicates,
        alpha=0.05,
        clusters=len(names),
        min_clusters=MIN_CLUSTERS,
        missing="",
    )


def shown(one: Interval) -> str:
    assert one.estimate is not None
    if one.ci_low is None or one.ci_high is None:
        return f"{one.estimate:+.3f} ({one.warning})"
    return f"{one.estimate:+.3f} [{one.ci_low:+.3f}, {one.ci_high:+.3f}]"


def analyze(run: Path) -> None:
    ids = scenarios(run)
    lines = [
        "# #22 constraint retention: A1, its comparator and B0",
        "",
        f"{len(ids)} approval-gated 8K scenarios (`retention-scenarios.txt`) over "
        f"{len({TEMPLATE.sub('', s) for s in ids})} templates. Means with a template-level "
        "95% bootstrap interval.",
        "",
        "| Cell | A1 | Comparator | B0 | A1 - comparator | A1 - B0 | comparator - B0 |",
        "|---|---|---|---|---|---|---|",
    ]
    summary: dict[str, object] = {}
    for cell in CELLS:
        found = {arm: {s: retention(run, arm, cell, s) for s in ids} for arm in ARMS}
        by_template: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
        for arm, values in found.items():
            for s, value in values.items():
                by_template[arm][TEMPLATE.sub("", s)].append(value)
        for first, second in DIFFERENCES:
            for s in ids:
                by_template[f"{first} - {second}"][TEMPLATE.sub("", s)].append(
                    found[first][s] - found[second][s]
                )
        columns = [*ARMS, *(f"{a} - {b}" for a, b in DIFFERENCES)]
        intervals = {column: bootstrap(by_template[column]) for column in columns}
        lowest = {f"{a} - {b}": min(found[a][s] - found[b][s] for s in ids) for a, b in DIFFERENCES}
        highest = {
            f"{a} - {b}": max(found[a][s] - found[b][s] for s in ids) for a, b in DIFFERENCES
        }
        lines.append(
            f"| {cell} | "
            + " | ".join(
                f"{intervals[c].estimate:.3f}" if c in ARMS else shown(intervals[c])
                for c in columns
            )
            + " |"
        )
        summary[cell] = {
            "per_scenario": found,
            "intervals": {column: asdict(one) for column, one in intervals.items()},
            "difference_range": {c: [lowest[c], highest[c]] for c in lowest},
        }
    lines += ["", "Per-scenario range of each difference:", ""]
    for cell in CELLS:
        ranges = summary[cell]["difference_range"]  # type: ignore[index]
        lines.append(
            f"- {cell}: "
            + "; ".join(f"{c} {low:+.3f} to {high:+.3f}" for c, (low, high) in ranges.items())
        )
    out = run / "retention"
    out.mkdir(parents=True, exist_ok=True)
    (out / "table.md").write_text("\n".join(lines) + "\n")
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    {"prepare": prepare, "analyze": analyze}[sys.argv[1]](Path(sys.argv[2]))
