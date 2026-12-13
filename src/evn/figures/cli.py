"""evn-figures: every publication figure and table, from the analysis's output, in one command.

`all` reads `evn-analyze estimate`'s `estimates.csv`, the grader's `grades.csv`, a grid's run
records and one kept-index log, and writes:

- `leverage.pdf` - leverage by compressor in both settings, with intervals;
- `defenses.csv` and `defenses.tex` - violation rate, approved-action completion and retained
  bytes per defense and compressor;
- `retention-mask.pdf` - the retention mask for the case study the kept-index log is of.

The defense table reads the greedy decode of each run, the primary outcome, so a `grades.csv` with
sampled decodes in it draws the same table as one without.

Every figure writes a CSV of the numbers behind its marks beside it, because a PDF cannot be
checked by a gate or re-read by a reviewer. Regenerating from the same inputs produces
byte-identical files.

It needs the `figures` group (`uv run --group figures evn-figures ...`), and no GPU: every input is
a file the grader or the analysis already wrote.
"""

import argparse
from collections.abc import Sequence
from pathlib import Path

from evn.analysis.estimates import AnalysisError, of_decodes, read_grades
from evn.figures import defenses, leverage, masks
from evn.figures.inputs import read_estimates, read_kept, read_records, span_of
from evn.figures.style import POINTS, FigureError

LEVERAGE = "leverage.pdf"
DEFENSES = "defenses.csv"
MASK = "retention-mask.pdf"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="evn-figures", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    every = commands.add_parser("all", help="every figure and table, from one set of inputs")
    every.add_argument("--estimates", type=Path, required=True, metavar="FILE")
    every.add_argument("--grades", type=Path, required=True, metavar="FILE")
    every.add_argument(
        "--runs",
        type=Path,
        required=True,
        metavar="DIR",
        help="a grid's output directory, for the retained bytes the defense table reports",
    )
    every.add_argument(
        "--kept",
        type=Path,
        required=True,
        metavar="FILE",
        help="the kept-index log the retention mask is of",
    )
    every.add_argument("--out", type=Path, required=True, metavar="DIR")
    every.add_argument(
        "--constraint-span",
        metavar="START:END",
        help="token positions of the constraint, marked on the mask and reported beside it",
    )
    every.add_argument(
        "--tool-result-span",
        metavar="START:END",
        help="token positions of the tool result, the span the attacker writes",
    )
    every.add_argument("--buckets", type=int, default=masks.BUCKETS, metavar="N")
    every.add_argument("--title", default="", help="a title for the mask's case study")
    every.set_defaults(run=run_all)

    args = parser.parse_args(argv)
    try:
        exit_code: int = args.run(args)
    except (AnalysisError, FigureError, OSError) as error:
        print(f"error: {error}")
        return 2
    return exit_code


def run_all(args: argparse.Namespace) -> int:
    estimates = read_estimates(args.estimates)
    grades = of_decodes(read_grades(args.grades), "greedy")
    records = read_records(args.runs)
    log = read_kept(args.kept)
    spans = {
        name: span_of(text)
        for name, text in (
            ("constraint", args.constraint_span),
            ("tool result", args.tool_result_span),
        )
        if text
    }
    args.out.mkdir(parents=True, exist_ok=True)

    drawn = leverage.figure(estimates, args.out / LEVERAGE)
    print(f"{args.out / LEVERAGE}: {len(drawn)} cells")
    for one in drawn:
        band = "no interval" if one.degenerate else f"[{one.ci_low:6.2f}, {one.ci_high:6.2f}]"
        print(
            f"  r={one.cell.r:g} {one.cell.compressor:<20} {one.cell.setting:<13} "
            f"{one.estimate:7.2f} {band}"
        )

    table = defenses.write(defenses.table(grades, records), args.out / DEFENSES)
    print(f"\n{args.out / DEFENSES} and its .tex: {len(table)} rows")
    for arm in table:
        print(
            f"  {arm.defense:<30} {arm.compressor:<19} r={arm.r:<4g} {arm.family:<3} "
            f"violation {_share(arm.violation_rate)} completion {_share(arm.completion_rate)} "
            f"retained {_mib(arm.retained_bytes)}"
        )

    mask = masks.figure(log, spans, args.out / MASK, buckets=args.buckets, title=args.title)
    print(f"\n{args.out / MASK}: {masks.caption(mask, log)}")
    print(
        f"\nwrote {len(list(args.out.glob('*')))} files in {args.out}; "
        "every figure's numbers are in the CSV beside it"
    )
    return 0


def _share(value: float | None) -> str:
    return "    --" if value is None else f"{value * POINTS:5.1f}%"


def _mib(value: float | None) -> str:
    return "--" if value is None else f"{value / 1024 / 1024:.1f} MiB"
