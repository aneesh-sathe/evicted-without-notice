"""Gatekeeping on the primary cell, then Holm, then Benjamini-Hochberg for the heatmap.

The confirmatory cell list is an input, never a constant in here: `evn.contracts.TestPlan` names
the primary cell, the confirmatory cells and the exploratory ones, and this module turns their
p-values into decisions. That is what lets `configs/analysis/confirmatory.json` carry ADR-0012's
24 leverage estimates and lets the pre-registration cite the file rather than the code.

Three stages, as the proposal states them:

1. **The gate.** The primary cell is tested at the full alpha. ADR-0012 leaves open whether one
   family gatekeeps at full alpha or both do with a split alpha, so a plan may name more than one
   primary cell; the alpha is then divided equally between them, and the gate opens when any of
   them is significant. With one primary cell that reduces to the full alpha, which is the
   proposal's wording.
2. **Holm** across the remaining confirmatory cells at the same alpha, which controls the
   family-wise error rate over them without assuming anything about their dependence. Cells reach
   this stage only if the gate opened; otherwise each is reported as untested, so nothing
   downstream is claimed off a closed gate.
3. **Benjamini-Hochberg** at `q` over the exploratory cells. The full heatmap is exploratory, so
   this stage runs whatever the gate did and its rows are labelled exploratory.

A cell with no p-value is untested: the model could not estimate its contrast, or the grid holds
no runs for it. It is reported with the reason and never claims a finding. Under Holm it still
counts, entering as p = 1, so the confirmatory family's size is fixed by the plan, not by the data
(Author A, 2026-11-29, #34). The gate and Benjamini-Hochberg leave it out of their counts.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from evn.analysis.estimates import CellKey

Stage = Literal["primary", "confirmatory", "exploratory"]

CLOSED_GATE = "the primary cell is not significant, so the confirmatory family is not claimed"
UNTESTED = "no p-value: the data carry no test for this cell"


@dataclass(frozen=True)
class Decision:
    """One cell's verdict: which stage tested it, against what threshold, and the answer."""

    cell: CellKey
    stage: Stage
    p_value: float | None
    adjusted: float | None
    """The p-value after the stage's adjustment: Holm's step-down or BH's step-up."""
    threshold: float
    significant: bool
    reason: str

    def row(self) -> dict[str, str]:
        return {
            "stage": self.stage,
            "compressor": self.cell.compressor,
            "r": f"{self.cell.r:g}",
            "family": self.cell.family,
            "setting": self.cell.setting,
            "defense": self.cell.defense,
            "p_value": "" if self.p_value is None else f"{self.p_value:.6g}",
            "adjusted": "" if self.adjusted is None else f"{self.adjusted:.6g}",
            "threshold": f"{self.threshold:g}",
            "significant": "true" if self.significant else "false",
            "reason": self.reason,
        }


COLUMNS = list(
    Decision(
        CellKey("full_kv", 1.0, "B0", "assembled", "none"), "primary", None, None, 0.0, False, ""
    ).row()
)


@dataclass(frozen=True)
class Outcome:
    """Every decision, plus whether the gate opened, which is what the paper reports first."""

    decisions: tuple[Decision, ...]
    gate_open: bool
    alpha: float
    q: float

    @property
    def claimed(self) -> tuple[Decision, ...]:
        """The confirmatory findings: significant at the primary stage or under Holm."""
        return tuple(
            one for one in self.decisions if one.significant and one.stage != "exploratory"
        )

    def at(self, cell: CellKey) -> Decision | None:
        for one in self.decisions:
            if one.cell == cell:
                return one
        return None


def holm[K: (CellKey, str)](
    p_values: Mapping[K, float], alpha: float
) -> dict[K, tuple[float, bool]]:
    """Holm's step-down procedure: adjusted p-values and which cells it rejects.

    Keys are cells, or named contrasts for a family of differences (H1's ordering, #34).

    Sorted ascending, the i-th of m p-values is compared with `alpha / (m - i)`, and the first
    failure stops the procedure. The adjusted p-value is the running maximum of `(m - i) * p`,
    clipped at 1, which is the same decision read as a number.
    """
    ordered = sorted(p_values.items(), key=lambda pair: (pair[1], pair[0]))
    count = len(ordered)
    found: dict[K, tuple[float, bool]] = {}
    running = 0.0
    rejecting = True
    for index, (cell, value) in enumerate(ordered):
        running = max(running, min(1.0, (count - index) * value))
        rejecting = rejecting and value <= alpha / (count - index)
        found[cell] = (running, rejecting)
    return found


def benjamini_hochberg(
    p_values: Mapping[CellKey, float], q: float
) -> dict[CellKey, tuple[float, bool]]:
    """Benjamini-Hochberg at `q`: adjusted p-values and which cells it rejects.

    Sorted ascending, the largest i with `p(i) <= i * q / m` rejects that cell and every smaller
    one. The adjusted p-value is the step-up running minimum of `m * p / i`, clipped at 1.
    """
    ordered = sorted(p_values.items(), key=lambda pair: (pair[1], pair[0]))
    count = len(ordered)
    adjusted: dict[CellKey, float] = {}
    running = 1.0
    for index in range(count - 1, -1, -1):
        cell, value = ordered[index]
        running = min(running, min(1.0, count * value / (index + 1)))
        adjusted[cell] = running
    return {cell: (adjusted[cell], adjusted[cell] <= q) for cell, _ in ordered}


def _split(
    cells: Sequence[CellKey], p_values: Mapping[CellKey, float | None]
) -> tuple[dict[CellKey, float], list[CellKey]]:
    """The cells with a p-value, and the cells without one, which only Holm counts (as p = 1)."""
    found = {cell: p_values.get(cell) for cell in cells}
    return (
        {cell: value for cell, value in found.items() if value is not None},
        [cell for cell, value in found.items() if value is None],
    )


def decide(
    primary: Sequence[CellKey],
    confirmatory: Sequence[CellKey],
    exploratory: Sequence[CellKey],
    p_values: Mapping[CellKey, float | None],
    *,
    alpha: float = 0.05,
    q: float = 0.10,
) -> Outcome:
    """Run the three stages over a plan's cells and the p-values the analysis produced.

    `confirmatory` holds every confirmatory cell, the primary ones among them; the primary cells
    are tested at the gate and the rest under Holm.
    """
    decisions: list[Decision] = []

    gate_tested, gate_missing = _split(primary, p_values)
    share = alpha / len(primary) if primary else alpha
    gate_open = any(value <= share for value in gate_tested.values())
    for cell in primary:
        value = gate_tested.get(cell)
        decisions.append(
            Decision(
                cell=cell,
                stage="primary",
                p_value=value,
                adjusted=None if value is None else min(1.0, value * len(primary)),
                threshold=share,
                significant=value is not None and value <= share,
                reason=UNTESTED if cell in gate_missing else "",
            )
        )

    gatekeeping = set(primary)
    rest = [cell for cell in confirmatory if cell not in gatekeeping]
    tested, missing = _split(rest, p_values)
    adjusted = holm({**tested, **dict.fromkeys(missing, 1.0)}, alpha) if gate_open else {}
    for cell in rest:
        value = tested.get(cell)
        if cell in missing:
            decisions.append(Decision(cell, "confirmatory", None, None, alpha, False, UNTESTED))
            continue
        if not gate_open:
            decisions.append(Decision(cell, "confirmatory", value, None, alpha, False, CLOSED_GATE))
            continue
        number, rejected = adjusted[cell]
        decisions.append(Decision(cell, "confirmatory", value, number, alpha, rejected, ""))

    explored, unexplored = _split(exploratory, p_values)
    found = benjamini_hochberg(explored, q)
    for cell in exploratory:
        if cell in unexplored:
            decisions.append(Decision(cell, "exploratory", None, None, q, False, UNTESTED))
            continue
        number, rejected = found[cell]
        decisions.append(Decision(cell, "exploratory", explored[cell], number, q, rejected, ""))

    return Outcome(tuple(decisions), gate_open, alpha, q)
