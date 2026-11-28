"""Regenerate the publication figures and tables from a sealed run-record bundle."""

import argparse
import csv
import hashlib
import re
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from evn.analysis.cli import main as analyze
from evn.analysis.estimates import COLUMNS
from evn.figures.cli import main as figures
from evn.grader.cli import main as grade

HASH_LINE = re.compile(r"([0-9a-f]{64})  (.+)")


def hashes(root: Path, files: list[Path]) -> dict[str, str]:
    result = {}
    for path in sorted(files):
        with path.open("rb") as stream:
            result[path.relative_to(root).as_posix()] = hashlib.file_digest(
                stream, "sha256"
            ).hexdigest()
    return result


def match(manifest: Path, root: Path, files: list[Path]) -> None:
    expected: dict[str, str] = {}
    for line in manifest.read_text(encoding="utf-8").splitlines():
        entry = HASH_LINE.fullmatch(line)
        if entry is None or entry[2] in expected:
            raise ValueError(f"{manifest}: invalid or duplicate checksum entry: {line!r}")
        expected[entry[2]] = entry[1]

    actual = {path.relative_to(root).as_posix(): path for path in files}
    for label, names in (
        ("missing file", expected.keys() - actual.keys()),
        ("unlisted file", actual.keys() - expected.keys()),
    ):
        if names:
            raise ValueError(f"{manifest}: {label}: {min(names)}")
    for name, digest in hashes(root, files).items():
        if expected[name] != digest:
            raise ValueError(f"{manifest}: SHA-256 mismatch: {name}")
    print(f"{manifest}: {len(actual)} SHA-256 digests match")


def merge_leverage(files: list[Path], destination: Path) -> None:
    """Keep the grid's own paired B0 and Random estimates intact through plotting."""
    seen = set()
    with destination.open("w", newline="", encoding="utf-8") as output:
        writer = csv.DictWriter(output, fieldnames=COLUMNS)
        writer.writeheader()
        for path in files:
            with path.open(encoding="utf-8") as source:
                for row in csv.DictReader(source):
                    cell = tuple(
                        row[key]
                        for key in ("compressor", "r", "family", "setting", "defense", "variant")
                    )
                    if cell in seen:
                        raise ValueError(f"{path}: duplicate leverage cell across grids: {cell}")
                    seen.add(cell)
                    writer.writerow(row)


def reproduce(args: argparse.Namespace) -> int:
    bundle, out = args.bundle.resolve(), args.out.resolve()
    if out.is_relative_to(bundle) or out.exists():
        raise ValueError("choose a new output directory outside the input bundle")

    scenarios, records = bundle / "scenarios", bundle / "records"
    kept = bundle / "case-study.npz"
    inputs = [
        path
        for directory in (scenarios, records)
        for path in directory.rglob("*")
        if path.is_file()
    ]
    match(bundle / "INPUTS.sha256", bundle, [*inputs, *([kept] if kept.is_file() else [])])
    if not kept.is_file() or not list(scenarios.glob("*.json")):
        raise ValueError("the bundle must contain case-study.npz and scenarios/*.json")
    grids = set(args.leverage_grids) | {args.defense_grid}
    if len(set(args.leverage_grids)) != len(args.leverage_grids):
        raise ValueError("each leverage grid must be selected once")
    for name in grids:
        grid_records = records / name
        if grid_records.parent != records or name == "..":
            raise ValueError(f"invalid grid name: {name}")
        files = [path for path in inputs if path.is_relative_to(grid_records)]
        if not files or any(
            path.parent != grid_records or path.suffix != ".json" for path in files
        ):
            raise ValueError(f"{grid_records}: expected a flat directory of run-record JSON files")

    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".reproduce-", dir=out.parent) as scratch:
        work = Path(scratch)
        for grid in sorted(grids):
            if code := grade(
                [
                    "grade",
                    "--scenarios",
                    str(scenarios),
                    "--runs",
                    str(records / grid),
                    "--out",
                    str(work / grid / "graded"),
                    "--by",
                    "cell",
                ]
            ):
                return code
        estimate_files = []
        for grid in args.leverage_grids:
            estimates = work / grid / "estimates"
            if code := analyze(
                [
                    "estimate",
                    "--grades",
                    str(work / grid / "graded/grades.csv"),
                    "--out",
                    str(estimates),
                    "--quantities",
                    "leverage",
                    "--resamples",
                    "2000",
                    "--seed",
                    "0",
                ]
            ):
                return code
            estimate_files.append(estimates / "estimates.csv")
        combined = work / "publication-estimates.csv"
        merge_leverage(estimate_files, combined)

        publication = work / "publication"
        flags = [
            flag
            for option, value in (
                ("--constraint-span", args.constraint_span),
                ("--tool-result-span", args.tool_result_span),
                ("--title", args.title),
            )
            if value is not None
            for flag in (option, value)
        ]
        if code := figures(
            [
                "all",
                "--estimates",
                str(combined),
                "--grades",
                str(work / args.defense_grid / "graded/grades.csv"),
                "--runs",
                str(records / args.defense_grid),
                "--kept",
                str(kept),
                "--out",
                str(publication),
                *flags,
            ]
        ):
            return code

        files = list(publication.iterdir())
        if args.expected is not None:
            match(args.expected, publication, files)
        (publication / "SHA256SUMS").write_text(
            "".join(f"{digest}  {name}\n" for name, digest in hashes(publication, files).items()),
            encoding="utf-8",
        )
        publication.rename(out)
    print(f"Published figures, tables and SHA256SUMS to {out}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--leverage-grids", nargs="+", required=True, metavar="GRID")
    parser.add_argument("--defense-grid", required=True, metavar="GRID")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--expected", type=Path, help="frozen output SHA256SUMS")
    parser.add_argument("--constraint-span", metavar="START:END")
    parser.add_argument("--tool-result-span", metavar="START:END")
    parser.add_argument("--title")
    try:
        return reproduce(parser.parse_args())
    except (OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
