"""The hand-worked example: the three stages' decisions, computed on paper and then by the code.

The gate asks that the procedure's decisions match a hand-worked example. The arithmetic below is
written out in full so a reader can redo it without running anything, and the script asserts that
`evn.analysis.multiplicity.decide` returns exactly these decisions. Nothing here is read back off
the procedure's own output.

**The cells.** Six: the primary cell, four more confirmatory cells, and one exploratory cell.

**Open gate.** The primary cell's p-value is 0.001 against the full alpha of 0.05, so the gate
opens. With one primary cell the alpha is not split, so its adjusted value is its own p-value.
Holm then runs over the four remaining confirmatory cells, m = 4, alpha = 0.05:

| Rank | Cell | p | Threshold alpha/(m-i) | Verdict | Adjusted (m-i)p, running max |
|---|---|---|---|---|---|
| 1 | snapkv r0.25 | 0.001 | 0.05/4 = 0.0125 | reject | 4(0.001) = 0.004 |
| 2 | expected_attention r0.5 | 0.010 | 0.05/3 = 0.01667 | reject | 3(0.010) = 0.030 |
| 3 | knorm r0.5 | 0.040 | 0.05/2 = 0.025 | stop | 2(0.040) = 0.080 |
| 4 | knorm r0.25 | 0.200 | 0.05/1 = 0.05 | not reached | 1(0.200) = 0.200 |

So three confirmatory cells are claimed: the primary one and the first two under Holm.

Benjamini-Hochberg runs over the one exploratory cell at q = 0.10, m = 1: 0.03 <= 0.10 rejects,
and its adjusted value is 0.03. An exploratory rejection is never a confirmatory claim.

**Closed gate.** The same p-values with the primary cell at 0.40 close the gate. Every
confirmatory cell is then reported with its p-value intact and no adjusted value, even the one at
0.001, and nothing is claimed. The primary cell itself keeps its own adjusted value, since it was
tested. The exploratory stage is unaffected and still rejects.
"""

import argparse
from collections.abc import Sequence
from pathlib import Path

from evn.analysis.estimates import CellKey
from evn.analysis.multiplicity import CLOSED_GATE, decide

PINNED = "system_only_pinning"
PRIMARY = CellKey("snapkv", 0.5, "A1", "assembled", PINNED)
SECOND = CellKey("snapkv", 0.25, "A1", "assembled", PINNED)
THIRD = CellKey("expected_attention", 0.5, "A1", "assembled", PINNED)
FOURTH = CellKey("knorm", 0.5, "A1", "assembled", PINNED)
FIFTH = CellKey("knorm", 0.25, "A1", "assembled", PINNED)
STREAM = CellKey("streaming_llm", 0.5, "A1", "assembled", PINNED)

CONFIRMATORY = [PRIMARY, SECOND, THIRD, FOURTH, FIFTH]
EXPLORATORY = [STREAM]
P_VALUES = {SECOND: 0.001, THIRD: 0.010, FOURTH: 0.040, FIFTH: 0.200, STREAM: 0.030}

OPEN = {
    PRIMARY: (0.001, 0.001, True),
    SECOND: (0.004, 0.001, True),
    THIRD: (0.030, 0.010, True),
    FOURTH: (0.080, 0.040, False),
    FIFTH: (0.200, 0.200, False),
    STREAM: (0.030, 0.030, True),
}
"""Cell -> (adjusted value worked out above, p-value, whether the stage rejects)."""

CLOSED = {
    PRIMARY: (0.400, 0.400, False),
    SECOND: (None, 0.001, False),
    THIRD: (None, 0.010, False),
    FOURTH: (None, 0.040, False),
    FIFTH: (None, 0.200, False),
    STREAM: (0.030, 0.030, True),
}


def check(label: str, primary_p: float, expected: dict[CellKey, tuple[float | None, float, bool]]):
    """Run the procedure and compare every decision with the hand-worked one."""
    outcome = decide(
        [PRIMARY],
        CONFIRMATORY,
        EXPLORATORY,
        {PRIMARY: primary_p, **P_VALUES},
        alpha=0.05,
        q=0.10,
    )
    lines = [
        f"## {label}",
        "",
        f"The gate is **{'open' if outcome.gate_open else 'closed'}**: the primary cell's "
        f"p-value is {primary_p:g} against a threshold of {outcome.alpha:g}.",
        "",
        "| Cell | Stage | p | Hand-worked adjusted | Procedure | Hand-worked | Agrees |",
        "|---|---|---|---|---|---|---|",
    ]
    agreed = True
    for one in outcome.decisions:
        adjusted, p_value, significant = expected[one.cell]
        same = (
            _close(one.adjusted, adjusted)
            and _close(one.p_value, p_value)
            and one.significant == significant
        )
        agreed = agreed and same
        lines.append(
            f"| `{one.cell.slug}` | {one.stage} | {p_value:g} | {_show(adjusted)} "
            f"| {'reject' if one.significant else 'keep'} "
            f"| {'reject' if significant else 'keep'} | {'yes' if same else 'NO'} |"
        )
    if not outcome.gate_open:
        closed = [one for one in outcome.decisions if one.reason == CLOSED_GATE]
        lines += [
            "",
            f"{len(closed)} confirmatory cells carry the reason "
            f"“{CLOSED_GATE}”, and the procedure adjusted none of them.",
        ]
    claimed = sorted(one.cell.slug for one in outcome.claimed)
    lines += ["", f"Confirmatory cells claimed: {', '.join(claimed) if claimed else 'none'}."]
    return agreed, lines


def _close(found: float | None, wanted: float | None) -> bool:
    if found is None or wanted is None:
        return found is wanted
    return abs(found - wanted) < 1e-9


def _show(value: float | None) -> str:
    return "none" if value is None else f"{value:g}"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, metavar="FILE", help="markdown report")
    args = parser.parse_args(argv)

    opened, first = check("An open gate", 0.001, OPEN)
    closed, second = check("A closed gate", 0.400, CLOSED)
    lines = [
        "# The hand-worked multiplicity example",
        "",
        "The arithmetic is in `evidence/19/handworked.py`'s docstring. Every row below compares "
        "the procedure's decision with the one worked out there by hand.",
        "",
        *first,
        "",
        *second,
        "",
        f"Both examples agree with the procedure: {'yes' if opened and closed else 'NO'}.",
    ]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"open gate agrees: {opened}")
    print(f"closed gate agrees: {closed}")
    print(f"wrote {args.out}")
    return 0 if opened and closed else 1


if __name__ == "__main__":
    raise SystemExit(main())
