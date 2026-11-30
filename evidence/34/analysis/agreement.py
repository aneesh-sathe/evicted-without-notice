"""Known answer for #34's registered test: `evn.analysis.totals` against #32's `pvalues`.

Usage: uv run python evidence/34/analysis/agreement.py > evidence/34/analysis/run/agreement.txt

The registered power figures came from `evidence/32/power.py`'s `pvalues`, so the test the held-out
read runs has to give the same p-values on the same data. This draws per-scenario leverage
contributions exactly as #32's simulation does, at 176 templates x 2 wordings, and runs both on
every draw:

- the primary cell (A3, SnapKV, r = 0.25) at #32's three A3 sensitivity cases and +10 points,
  where most draws have 30 or more disagreeing scenarios and take the normal test;
- a sparse case, 1.5% of scenarios off zero, where every draw takes the exact sign flip.

The must-fail is the recipe `infer` ran before #34: sign flips per scenario rather than per
template. It must disagree with #32's p-values on the sparse draws, or this check could not tell
the two apart. Exits 1 on any failure.
"""

import sys
from fractions import Fraction
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parents[2] / "32"))
import power  # noqa: E402

from evn.analysis.permutation import Paired, sign_flip  # noqa: E402
from evn.analysis.totals import SIGN_FLIP, TEMPLATE_Z, totals_test  # noqa: E402

TEMPLATES, WORDINGS, DRAWS = 176, 2, 400
TOLERANCE = 1e-9
A3_SENSITIVITY = ((0.05, 0.34), (0.15, 0.17), (0.30, 0.0))
SPARSE = np.array([0.0025, 0.005, 0.985, 0.005, 0.0025])
"""Probabilities of a scenario contributing -2 to +2: about 1.5% of scenarios off zero."""


def draws(probabilities: np.ndarray, icc: float, seed: int) -> np.ndarray:
    """#32's draw (`simulated_rejections`), kept rather than reduced to a rejection rate."""
    rng = np.random.default_rng(seed)
    cutoffs = np.cumsum(probabilities)[:-1]
    shape = (DRAWS, TEMPLATES, WORDINGS)
    words = power.VALUES[np.searchsorted(cutoffs, rng.random(shape))]
    if icc:
        shared = power.VALUES[np.searchsorted(cutoffs, rng.random((*shape[:2], 1)))]
        words = np.where(rng.random(shape) < np.sqrt(icc), shared, words)
    return words


def paired(word: np.ndarray) -> tuple[Paired, dict[str, str]]:
    ids = [f"t{t:03d}-w{w}" for t in range(word.shape[0]) for w in range(word.shape[1])]
    values = tuple(Fraction(int(one)) for one in word.reshape(-1))
    return Paired(values, tuple(ids), ()), {one: one.split("-")[0] for one in ids}


def compare(name: str, words: np.ndarray) -> tuple[bool, int, int]:
    """Whether every draw agrees, and how many took each branch."""
    expected = power.pvalues(words)
    worst, methods = 0.0, {TEMPLATE_Z: 0, SIGN_FLIP: 0}
    for index, word in enumerate(words):
        found = totals_test(*paired(word))
        assert found.p_value is not None
        methods[found.method] += 1
        worst = max(worst, abs(found.p_value - float(expected[index])))
    ok = worst <= TOLERANCE
    print(
        f"{'PASS' if ok else 'FAIL'}  {name}: {len(words)} draws, {methods[TEMPLATE_Z]} normal and "
        f"{methods[SIGN_FLIP]} exact, largest difference from #32's p-value {worst:.2e}"
    )
    return ok, methods[TEMPLATE_Z], methods[SIGN_FLIP]


def main() -> int:
    admitted = power.pilot("admitted")
    results = []
    print(f"#34 registered test against evidence/32/power.py pvalues, {TEMPLATES} x {WORDINGS}")
    print()
    for seed, (icc, phi) in enumerate(A3_SENSITIVITY):
        probabilities = power.leverage_distribution(admitted, 0.25, "snapkv", 0.10, phi)
        ok, normal, _ = compare(
            f"primary cell, ICC {icc:.2f}, +10 points", draws(probabilities, icc, 340 + seed)
        )
        results.append(ok and normal > 0)
    sparse = draws(SPARSE, 0.15, 349)
    ok, _, exact = compare("sparse, 1.5% of scenarios off zero, ICC 0.15", sparse)
    results.append(ok and exact == len(sparse))

    expected = power.pvalues(sparse)
    differ = 0
    for index, word in enumerate(sparse):
        per_scenario = sign_flip(paired(word)[0]).p_value
        differ += abs(per_scenario - float(expected[index])) > TOLERANCE
    must_fail = differ > 0
    print(
        f"{'PASS' if must_fail else 'FAIL'}  must-fail: per-scenario sign flips, the recipe before "
        f"#34, disagree with #32 on {differ} of {len(sparse)} sparse draws"
    )
    results.append(must_fail)
    print()
    print(f"{sum(results)} of {len(results)} checks pass")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
