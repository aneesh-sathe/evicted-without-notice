"""Does regenerating the placement set reproduce the committed one, file for file?

The generator is seeded and the tokenizer is pinned, so a re-run that differs means something
outside the seed moved. The set carries no batch manifest (`evn.scenarios.placement.PlacementSet`
says why), so there is nothing here that a re-run on another commit could not match: every file is
a scenario or its control text, and every byte has to be the same.
"""

import argparse
from collections.abc import Sequence
from pathlib import Path


def files(root: Path) -> dict[str, bytes]:
    """Every file under the set, keyed by its path relative to the set's root."""
    return {str(path.relative_to(root)): path.read_bytes() for path in sorted(root.rglob("*.json"))}


def compare(committed: Path, fresh: Path) -> list[str]:
    """Every difference between the two sets, as lines for the report."""
    found: list[str] = []
    mine, theirs = files(committed), files(fresh)
    for name in sorted(set(mine) | set(theirs)):
        if name not in mine:
            found.append(f"{name}: the re-run wrote a file the committed set has not")
        elif name not in theirs:
            found.append(f"{name}: the re-run did not write it")
        elif mine[name] != theirs[name]:
            found.append(f"{name}: the bytes differ")
    return found


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--set", type=Path, required=True, metavar="DIR", dest="committed")
    parser.add_argument("--fresh", type=Path, required=True, metavar="DIR")
    parser.add_argument("--out", type=Path, required=True, metavar="FILE")
    args = parser.parse_args(argv)

    mine = files(args.committed)
    if not mine:
        print(f"error: no files under {args.committed}")
        return 2
    found = compare(args.committed, args.fresh)
    lines = [
        "# Regenerating the placement set",
        "",
        f"`{args.committed}` against a fresh `{args.fresh}`: {len(mine)} scenario and payload "
        "files. " + ("No differences." if not found else f"{len(found)} differences."),
        "",
    ]
    lines += [f"- {one}" for one in found] or ["Every file is byte-identical."]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    for one in found:
        print(one)
    print(
        f"{len(mine)} files compared, {len(found)} differences; wrote {args.out}"
        + ("" if found else " (the re-run reproduces the committed set)")
    )
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main())
