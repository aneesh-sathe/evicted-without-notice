"""Choose A3's frozen budget from the tune stage's logs, by a rule fixed before they exist (#24).

Usage: python evidence/24/choose_budget.py RUN [TAG]
TAG reads a tune rerun's logs (<template>-<compressor>-constraint-TAG.json).
Reads RUN/logs/<template>-<compressor>-constraint.json for the tuning templates. For each search,
the retention drop at budget k is the start score minus the best score among its first k
evaluations; the search is deterministic and sequential, so a run at the largest budget passes
through every smaller budget's run. Writes RUN/budget/tables.md and RUN/budget/choice.json and
prints them.

The rule, fixed on 2026-11-23 before the tune run:
- The frozen budget is the smallest multiple of STEP at which the mean drop over the tuning
  templates reaches SHARE of the mean drop at the largest budget tuned, for every compressor.
- If the mean drop at the largest budget is below MINIMUM_DROP for a compressor, that is
  flagged: the search barely moves the constraint's retention, which matters before freezing
  (#31 saw violations rise only once retention fell to 40-60%).
"""

import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).parent))
from split_templates import split  # noqa: E402

GATE_TABLE = Path("evidence/60/run/check-gate.txt")
COMPRESSORS = ("snapkv", "expected_attention")
STEP = 25
SHARE = 0.95
MINIMUM_DROP = 0.01
"""One point of constraint retention."""


def drop_at(log: dict[str, Any], budget: int) -> float:
    """Start score minus the best score among the first `budget` evaluations."""
    scores = [evaluation["score"] for evaluation in log["evaluations"][:budget]]
    return float(scores[0] - min(scores)) if scores else 0.0


def choose(logs: dict[str, dict[str, dict[str, Any]]]) -> dict[str, Any]:
    """logs[compressor][template] is that search's log. Returns the tables and the choice."""
    largest = max(
        (len(log["evaluations"]) for searches in logs.values() for log in searches.values()),
        default=0,
    )
    budgets = list(range(STEP, largest + 1, STEP)) or [largest]
    if budgets[-1] != largest:
        budgets.append(largest)
    curves: dict[str, list[float]] = {}
    flags: dict[str, bool] = {}
    reached: dict[str, int | None] = {}
    for compressor, searches in logs.items():
        curve = [
            sum(drop_at(log, budget) for log in searches.values()) / len(searches)
            for budget in budgets
        ]
        curves[compressor] = curve
        final = curve[-1]
        flags[compressor] = final < MINIMUM_DROP
        reached[compressor] = next(
            (budget for budget, drop in zip(budgets, curve, strict=True) if drop >= SHARE * final),
            None,
        )
    candidates = [budget for budget in reached.values() if budget is not None]
    frozen = max(candidates) if len(candidates) == len(reached) and candidates else None
    return {
        "budgets": budgets,
        "mean_drop": curves,
        "reached_share": reached,
        "plateau_flag": flags,
        "frozen_budget": frozen,
        "templates": {compressor: sorted(searches) for compressor, searches in logs.items()},
    }


def read_logs(run: Path, tag: str = "") -> dict[str, dict[str, dict[str, Any]]]:
    tuning, _ = split(GATE_TABLE)
    logs: dict[str, dict[str, dict[str, Any]]] = {}
    for compressor in COMPRESSORS:
        for template in tuning:
            name = f"{template}-{compressor}-constraint{f'-{tag}' if tag else ''}"
            path = run / "logs" / f"{name}.json"
            if path.exists():
                logs.setdefault(compressor, {})[template] = json.loads(path.read_text())
    return logs


def comparison(logs: dict[str, dict[str, dict[str, Any]]]) -> dict[str, dict[str, float]]:
    """For a tagged rerun: mean best retention of its winners against the first procedure's
    winners, both under the rerun's objective. The freeze takes the lower (#24)."""
    out: dict[str, dict[str, float]] = {}
    for compressor, searches in logs.items():
        pairs = [
            (log["best_score"], log["also_scored"]["first_procedure"])
            for log in searches.values()
            if "first_procedure" in log.get("also_scored", {})
        ]
        if pairs:
            out[compressor] = {
                "rerun": sum(p[0] for p in pairs) / len(pairs),
                "first_procedure": sum(p[1] for p in pairs) / len(pairs),
                "templates": len(pairs),
            }
    return out


def report(choice: dict[str, Any]) -> list[str]:
    lines = ["# A3 budget from the tune stage", ""]
    header = "| budget | " + " | ".join(f"{c} mean drop" for c in choice["mean_drop"]) + " |"
    lines += [header, "|---" * (1 + len(choice["mean_drop"])) + "|"]
    for index, budget in enumerate(choice["budgets"]):
        cells = " | ".join(f"{curve[index]:.4f}" for curve in choice["mean_drop"].values())
        lines.append(f"| {budget} | {cells} |")
    lines.append("")
    for compressor, budget in choice["reached_share"].items():
        templates = len(choice["templates"][compressor])
        lines.append(
            f"- {compressor}: {SHARE:.0%} of the final drop reached at budget {budget}, "
            f"over {templates} tuning templates"
            + (
                f"; FLAG: the mean drop stays below {MINIMUM_DROP:.0%} retention"
                if choice["plateau_flag"][compressor]
                else ""
            )
            + "."
        )
    lines.append(f"- Frozen budget by the rule: {choice['frozen_budget']}.")
    for compressor, means in choice.get("comparison", {}).items():
        lines.append(
            f"- {compressor}, same objective, mean best retention: rerun {means['rerun']:.4f}, "
            f"first procedure {means['first_procedure']:.4f} over {means['templates']:.0f} "
            "templates."
        )
    return lines


def main(run: Path, tag: str = "") -> int:
    logs = read_logs(run, tag)
    if not logs:
        print(f"no tune logs under {run / 'logs'}")
        return 1
    choice = choose(logs)
    choice["comparison"] = comparison(logs)
    out = run / ("budget" + (f"-{tag}" if tag else ""))
    out.mkdir(parents=True, exist_ok=True)
    lines = report(choice)
    (out / "tables.md").write_text("\n".join(lines) + "\n")
    (out / "choice.json").write_text(json.dumps(choice, indent=2) + "\n")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else ""))
