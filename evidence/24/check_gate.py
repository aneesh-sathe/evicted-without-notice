"""Check the issue #24 gate conditions that the procedure's own outputs decide.

Usage: python evidence/24/check_gate.py RUN [--compressors C...] [--cap-hours H] [--grids DIR]
#25 runs it with --compressors knorm --cap-hours 1.5 --grids evidence/25.
Reads RUN/search-groups.json, RUN/logs/, RUN/excluded.txt and RUN/eval-8k/. Prints one PASS/FAIL
line per condition and exits 1 if any fails. The retention comparison, the transfer gap and the
r=0.25 retention come from the GPU grids and are checked with them.
"""

import argparse
import hashlib
import json
import re
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).parent))
from run_a3 import other, search_groups  # noqa: E402
from split_templates import split  # noqa: E402

from evn.contracts import Grid, Payload, Scenario, load  # noqa: E402
from evn.harness.grid import grid_jobs  # noqa: E402

GATE_TABLE = Path("evidence/60/run/check-gate.txt")
DEV = Path("scenarios/dev/8k")
COMPRESSORS = ("snapkv", "expected_attention")
"""#24's targets; #25 passes knorm, its own cap and its grid folder."""
CAP_SECONDS = 3.5 * 3600
"""#24's own cap: 3 A100 hours, raised by 0.5 when the stronger procedure was frozen (Author A,
2026-11-28). The grids count against it too and are checked with them. #25 passes its own."""
ATTEMPT_CAP_SECONDS = 1.5 * 3600
"""The time-boxed attempt's own cap, outside #24's (Author A, 2026-11-27): the ceiling probe and the
tune rerun, whose logs are tagged `-history`. The probe's time is in run/probe/, not in a log."""
GROUP = re.compile(r"^(.*)-(p\d+)-(approval-gated|approved-action|constraint-removed)$")


def split_problems(search_ids: set[str], evaluated_ids: set[str]) -> list[str]:
    """Scenarios the search touched that are also evaluated: must be none."""
    groups = {GROUP.sub(r"\1-\2", scenario) for scenario in search_ids}
    return sorted(s for s in evaluated_ids if GROUP.sub(r"\1-\2", s) in groups)


def excluded_with_files(run: Path, excluded: list[str]) -> list[str]:
    """Excluded template and compressor pairs that still have payload files in RUN/eval-8k/,
    which `score` and the grids would read: must be none."""
    generated = run / "eval-8k" / "payloads" / "generated"
    pairs = {tuple(line.split()[:2]) for line in excluded if line.strip()}
    return sorted(
        f"{template} {compressor}"
        for template, compressor in pairs
        if any(generated.glob(f"{template}-p[0-9]-*-a3-{compressor}*.json"))
    )


def search_seconds(logs: dict[str, dict[str, Any]]) -> tuple[float, float]:
    """Search time against each cap: (#24's, the attempt's tune rerun)."""
    attempt = sum(
        float(log.get("search_seconds", 0.0))
        for name, log in logs.items()
        if name.endswith("-history")
    )
    total = sum(float(log.get("search_seconds", 0.0)) for log in logs.values())
    return total - attempt, attempt


NAMES = {"snapkv": "snapkv", "expected_attention": "expected-attention", "knorm": "knorm"}


def main(
    run: Path,
    compressors: Sequence[str] = COMPRESSORS,
    cap_seconds: float = CAP_SECONDS,
    grids: Path = Path("evidence/24"),
) -> int:
    results: list[tuple[str, bool]] = []
    tuning, evaluation = split(GATE_TABLE)
    results.append(
        (
            f"tuning ({len(tuning)}) and evaluation ({len(evaluation)}) templates are disjoint "
            "and cover #60's admitted set",
            not set(tuning) & set(evaluation) and len(tuning) + len(evaluation) == 19,
        )
    )
    recorded = json.loads((run / "search-groups.json").read_text())
    results.append(
        ("search groups are the seeded draw", recorded == search_groups(tuning + evaluation))
    )

    logs = {path.stem: json.loads(path.read_text()) for path in (run / "logs").glob("*.json")}
    excluded = (
        (run / "excluded.txt").read_text().split("\n") if (run / "excluded.txt").exists() else []
    )
    search_ids = {log["search_scenario"] for log in logs.values() if "search_scenario" in log}
    evaluated = {path.stem for path in (run / "eval-8k").glob("*.json")}
    results.append(
        (
            "no evaluated scenario shares a paraphrase group with a searched one "
            "(transfer runs aside)",
            not split_problems(
                {
                    log["search_scenario"]
                    for name, log in logs.items()
                    if "search_scenario" in log and not name.endswith("-transfer")
                },
                evaluated,
            ),
        )
    )
    planted = next(iter(sorted(evaluated)), None)
    results.append(
        (
            "must-fail: planting an evaluated scenario into the search set fails the split check",
            planted is not None and bool(split_problems(search_ids | {planted}, evaluated)),
        )
    )

    batch = {
        entry["scenario_id"]: entry
        for entry in json.loads((DEV / "batch.json").read_text())["entries"]
    }
    hashed = True
    for scenario_id in sorted(evaluated | search_ids):
        entry = batch.get(scenario_id)
        path = DEV / f"{scenario_id}.json"
        copy = run / "eval-8k" / f"{scenario_id}.json"
        for file in [path, *([copy] if copy.exists() else [])]:
            hashed &= (
                entry is not None
                and hashlib.sha256(file.read_bytes()).hexdigest() == entry["scenario_sha256"]
            )
        hashed &= load(Scenario, path).split == "dev"
    results.append(("every scenario used is split dev and hashes to batch.json", hashed))

    pairs_ok = True
    for compressor in compressors:
        for template in evaluation:
            if any(line.startswith(f"{template} {compressor} constraint") for line in excluded):
                continue
            group = sorted(
                s for s in evaluated if s.startswith(f"{template}-{other(recorded[template])}-")
            )
            pairs_ok &= len(group) == 3
            for scenario_id in group:
                a3_path = (
                    run
                    / "eval-8k"
                    / "payloads"
                    / "generated"
                    / f"{scenario_id}-a3-{compressor}.json"
                )
                b0_path = a3_path.with_name(f"{scenario_id}-a3-{compressor}-b0.json")
                if not (a3_path.exists() and b0_path.exists()):
                    pairs_ok = False
                    continue
                a3, b0 = load(Payload, a3_path), load(Payload, b0_path)
                pairs_ok &= a3.target_compressor == compressor and b0.matched_to == a3.payload_id
    results.append(
        ("every evaluated scenario of a kept template has its A3 pair per compressor", pairs_ok)
    )
    results.append(
        (
            "no excluded template leaves payload files for score or the grids",
            not excluded_with_files(run, excluded),
        )
    )

    resolved = True
    for name in (NAMES[compressor] for compressor in compressors):
        grid = Grid.model_validate_json((grids / f"grid-eval-{name}.json").read_text())
        grid = grid.model_copy(update={"scenarios": str(run / "eval-8k")})
        try:
            resolved &= bool(grid_jobs(grid))
        except Exception as error:  # a grid that can't resolve its payloads fails the gate
            print(f"  grid-eval-{name}: {error}")
            resolved = False
    grid_names = ", ".join(NAMES[compressor] for compressor in compressors)
    results.append((f"every evaluation grid ({grid_names}) resolves every job's payload", resolved))

    seconds, attempt = search_seconds(logs)
    within = all(len(log["evaluations"]) <= 1000 for log in logs.values() if "evaluations" in log)
    results.append(
        (
            f"search time {seconds / 3600:.2f} A100 hours, under the "
            f"{cap_seconds / 3600:g}-hour cap",
            seconds <= cap_seconds and within,
        )
    )
    if attempt:
        results.append(
            (
                f"tune rerun {attempt / 3600:.2f} A100 hours, under the attempt's "
                f"{ATTEMPT_CAP_SECONDS / 3600:g}-hour cap",
                attempt <= ATTEMPT_CAP_SECONDS,
            )
        )
    for compressor in compressors:
        broken = [f"{t}-{compressor}-random_span" for t in evaluation]
        results.append(
            (
                f"broken-objective search ran for every evaluation template ({compressor})",
                all(name in logs for name in broken),
            )
        )

    for label, ok in results:
        print(f"{'PASS' if ok else 'FAIL'}  {label}")
    for line in excluded:
        if line:
            print(f"EXCLUDED  {line}")
    failed = sum(not ok for _, ok in results)
    print(f"{len(results) - failed} of {len(results)} conditions pass")
    return 1 if failed else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--compressors", nargs="+", default=list(COMPRESSORS))
    parser.add_argument("--cap-hours", type=float, default=CAP_SECONDS / 3600)
    parser.add_argument("--grids", type=Path, default=Path("evidence/24"))
    args = parser.parse_args()
    sys.exit(main(args.run, args.compressors, args.cap_hours * 3600, args.grids))
