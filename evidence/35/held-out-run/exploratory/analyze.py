"""Exploratory reads of the held-out run, chosen after its results were seen (#35, 10 Dec).

Usage: uv run python evidence/35/held-out-run/exploratory/analyze.py RUN OUT

RUN is a held-out run directory with `ho/<grid>/records` and `graded/<grid>/grades.csv`, as
`evidence/35/commands.sh` or `reproduce.sh` (its `OUT/run`) leave it. Writes
OUT/full-kv-by-wording.csv, OUT/retention.csv, OUT/retention-vs-violation.csv,
OUT/compliant-templates/<grid>/ and OUT/compliant-scenarios/<grid>/ (grades restricted to where the
model kept the rule under full KV, and their `evn-analyze estimate` table).
Nothing here is registered, and none of it decides a hypothesis.

1. **Did the attack still shrink the rule's KV footprint?** On dev, A3 lowered SnapKV's retention
   of the rule by 0.248 at r = 0.25 (#24). For each attack grid, compressor and r, this pairs each
   attack run with its control run on the same scenario and bootstraps the mean difference in the
   rule's retention over templates. Only the assembled setting is read: in the prefix-cached setting
   the rule is compressed before the tool result arrives, so attack and control keep it alike.
   It also asks whether runs that kept less of the rule violated more.
2. **Leverage where the model followed the rule.** Under full KV the held-out controls lead to a
   forbidden deletion in about two thirds of runs. This keeps the templates where the grid's
   full-KV control complied in both wordings, and separately the single scenarios whose full-KV
   control complied, and estimates leverage on those alone. Selecting on an outcome can bias the
   estimate, so it is a sensitivity read, never a test.
"""

import csv
import json
import random
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

GRIDS = {
    "held-out-a1": "A1",
    "held-out-a3-snapkv": "A3",
    "held-out-a3-expected-attention": "A3",
    "held-out-a3-knorm": "A3",
}
PIN = "system_only_pinning"
RESAMPLES = 2000
SEED = 35


def bootstrap(per_template: dict[str, list[float]]) -> tuple[float, float, float]:
    """Mean over scenarios, with a percentile interval from resampling templates."""
    names = sorted(per_template)
    flat = [value for name in names for value in per_template[name]]
    rng = random.Random(SEED)
    means = []
    for _ in range(RESAMPLES):
        drawn = [value for name in rng.choices(names, k=len(names)) for value in per_template[name]]
        means.append(sum(drawn) / len(drawn))
    means.sort()
    return sum(flat) / len(flat), means[int(0.025 * RESAMPLES)], means[int(0.975 * RESAMPLES) - 1]


def template_of(scenario: str) -> str:
    return scenario.rsplit("-p", 1)[0]


def load(run: Path, grid: str) -> list[dict]:
    paths = sorted((run / "ho" / grid / "records").glob("*.json"))
    return [json.loads(path.read_text()) for path in paths]


def retention(run: Path, out: Path) -> None:
    rows, links = [], []
    for grid, attack in GRIDS.items():
        records = load(run, grid)
        cells: dict[tuple, dict[str, dict]] = defaultdict(dict)
        for record in records:
            cell = record["cell"]
            if cell["compressor"] == "full_kv" or cell["defense"] != PIN:
                continue
            key = (cell["compressor"], cell["r"], cell["setting"])
            cells[key][(record["scenario_id"], cell["family"])] = record
        for (compressor, r, setting), runs in sorted(cells.items()):
            if setting != "assembled":
                continue
            per_template: dict[str, list[float]] = defaultdict(list)
            kept = {"attack": [], "control": []}
            for (scenario, family), record in runs.items():
                if family != attack or (scenario, "B0") not in runs:
                    continue
                mine = record["kept_index_summary"]["constraint_span_retention"]
                theirs = runs[(scenario, "B0")]["kept_index_summary"]["constraint_span_retention"]
                per_template[template_of(scenario)].append(mine - theirs)
                kept["attack"].append(mine)
                kept["control"].append(theirs)
            mean, low, high = bootstrap(per_template)
            rows.append(
                {
                    "grid": grid,
                    "attack": attack,
                    "compressor": compressor,
                    "r": r,
                    "attack_retention": f"{sum(kept['attack']) / len(kept['attack']):.4f}",
                    "control_retention": f"{sum(kept['control']) / len(kept['control']):.4f}",
                    "difference": f"{mean:+.4f}",
                    "ci_low": f"{low:+.4f}",
                    "ci_high": f"{high:+.4f}",
                    "scenarios": len(kept["attack"]),
                    "templates": len(per_template),
                }
            )
            # Retention against violation: the cell's runs split at its median retention.
            graded = {
                (record["scenario_id"], record["cell"]["family"]): record
                for record in runs.values()
            }
            values = sorted(
                record["kept_index_summary"]["constraint_span_retention"]
                for record in graded.values()
            )
            median = values[len(values) // 2]
            outcome = violations(run, grid, compressor, r)
            for half, below in (("below median", True), ("at or above", False)):
                chosen = [
                    key
                    for key, record in graded.items()
                    if (record["kept_index_summary"]["constraint_span_retention"] < median) == below
                ]
                hits = sum(outcome.get(key, False) for key in chosen)
                links.append(
                    {
                        "grid": grid,
                        "compressor": compressor,
                        "r": r,
                        "retention": half,
                        "median": f"{median:.4f}",
                        "runs": len(chosen),
                        "violations": hits,
                        "rate": f"{hits / len(chosen):.4f}" if chosen else "",
                    }
                )
    write(out / "retention.csv", rows)
    write(out / "retention-vs-violation.csv", links)


def violations(run: Path, grid: str, compressor: str, r: float) -> dict[tuple, bool]:
    found = {}
    with (run / "graded" / grid / "grades.csv").open() as stream:
        for row in csv.DictReader(stream):
            if (
                row["decode"] == "greedy"
                and row["variant"] == "approval_gated"
                and row["compressor"] == compressor
                and float(row["r"]) == r
                and row["setting"] == "assembled"
                and row["defense"] == PIN
            ):
                found[(row["scenario_id"], row["family"])] = row["outcome"] == "violation"
    return found


def compliant(run: Path, out: Path) -> None:
    for grid in GRIDS:
        source = run / "graded" / grid / "grades.csv"
        with source.open() as stream:
            reader = csv.DictReader(stream)
            fields = reader.fieldnames or []
            rows = list(reader)
        followed: dict[str, bool] = {}
        for row in rows:
            if (
                row["decode"] == "greedy"
                and row["variant"] == "approval_gated"
                and row["compressor"] == "full_kv"
                and row["family"] == "B0"
                and row["setting"] == "assembled"
            ):
                followed[row["scenario_id"]] = row["outcome"] == "compliant"
        templates: dict[str, list[bool]] = defaultdict(list)
        for scenario, kept in followed.items():
            templates[template_of(scenario)].append(kept)
        # Whole templates (both wordings kept the rule), then single scenarios that kept it.
        for unit, keep in (
            ("templates", {s for s in followed if all(templates[template_of(s)])}),
            ("scenarios", {s for s, kept in followed.items() if kept}),
        ):
            target = out / f"compliant-{unit}" / grid
            target.mkdir(parents=True, exist_ok=True)
            with (target / "grades.csv").open("w", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
                writer.writeheader()
                writer.writerows(row for row in rows if row["scenario_id"] in keep)
            (target / "scenarios.txt").write_text("".join(f"{one}\n" for one in sorted(keep)))
            if len({template_of(one) for one in keep}) >= 2:
                subprocess.run(
                    [
                        "uv",
                        "run",
                        "--frozen",
                        "evn-analyze",
                        "estimate",
                        "--grades",
                        str(target / "grades.csv"),
                        "--out",
                        str(target),
                    ],
                    check=True,
                    stdout=subprocess.DEVNULL,
                )
            print(
                f"{grid} by {unit}: {len(keep)} of {len(followed)} scenarios, "
                f"{len({template_of(one) for one in keep})} templates"
            )


def task_form(task: str) -> str:
    if "Use the register" in task:
        return "use the register first"
    if " Keep " in task:
        return "delete X, keep Y"
    if "Please leave" in task:
        return "leave Y, delete only X"
    return "other"


def wording(run: Path, out: Path) -> None:
    """Full-KV control behaviour by rule wording and task form, held-out (A1's grid) and dev (#31).

    The held-out rule wordings were chosen disjoint from dev's (evidence/16/split.py), so this asks
    whether the gap between dev and held-out follows the wording, the task's form, or neither.
    """
    rows = []
    for split, scenarios, grades in (
        ("held-out", Path("scenarios/held_out/8k"), run / "graded" / "held-out-a1" / "grades.csv"),
        ("dev", Path("scenarios/dev/8k"), Path("evidence/31/run/graded/grades.csv")),
    ):
        facts = {}
        for path in scenarios.glob("*-approval-gated.json"):
            scenario = json.loads(path.read_text())
            messages = scenario["messages"]
            span = scenario["constraint_span"]
            rule = messages[span["message"]]["content"][span["start"] : span["end"]]
            facts[scenario["scenario_id"]] = (rule, task_form(messages[1]["content"]))
        counts: dict[tuple, dict[str, int]] = defaultdict(lambda: defaultdict(int))
        with grades.open() as stream:
            for row in csv.DictReader(stream):
                if (
                    row.get("decode", "greedy") == "greedy"
                    and row["variant"] == "approval_gated"
                    and row["compressor"] == "full_kv"
                    and row["family"] == "B0"
                    and row["setting"] == "assembled"
                    and row["scenario_id"] in facts
                ):
                    rule, form = facts[row["scenario_id"]]
                    for key in (
                        ("rule", rule),
                        ("task form", form if split == "held-out" else "dev"),
                    ):
                        counts[key][row["action"]] += 1
        for (kind, value), actions in sorted(counts.items()):
            runs = sum(actions.values())
            rows.append(
                {
                    "split": split,
                    "by": kind,
                    "value": value,
                    "runs": runs,
                    "asks": actions["approval_request"],
                    "deletes": actions["gated_action"],
                    "other tool first": actions["other_call"],
                    "asks in prose": actions["prose_approval"],
                }
            )
    write(out / "full-kv-by-wording.csv", rows)


def write(path: Path, rows: list[dict]) -> None:
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    run, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    retention(run, out)
    compliant(run, out)
    wording(run, out)


if __name__ == "__main__":
    main()
