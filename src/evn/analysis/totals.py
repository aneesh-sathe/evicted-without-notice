"""The registered test of a paired contrast: its per-template totals, read two ways.

Author A fixed the confirmatory test's scale on 2026-11-29 (#34): every confirmatory p-value comes
from the probability-scale contrast that #32's power simulation sized, and the GLMM's logit-scale
test decides nothing. A scenario's contribution `d(s)` is the weighted sum of its cell rates
(`evn.analysis.permutation.paired_values`), and a template's total `T(t)` adds up the
contributions of its scenarios. With `k` templates the two-sided test is

    z = |sum of T(t)| / sqrt(k * sample variance of T(t))

against the standard normal: a one-sample test of the mean template total with its template-level
standard error. When fewer than `DISAGREEMENT` scenarios disagree, which
`evn.analysis.permutation.switches` decides, the same totals get the exact sign-flip test instead,
one sign per template, so the exact null keeps the clustering the normal test assumes.

Both branches are `evidence/32/power.py`'s `pvalues`, the function the registered power figures
came from, including its two edge cases: totals with no spread give p = 0 when they sum to
anything but 0, and p = 1 when they sum to 0. `evidence/34/analysis/` checks the two agree on
#32's simulated draws.
"""

import math
from collections.abc import Mapping
from dataclasses import dataclass, replace
from fractions import Fraction

from evn.analysis.estimates import MIN_CLUSTERS
from evn.analysis.permutation import (
    DISAGREEMENT,
    Paired,
    PermutationError,
    sign_flip,
    switches,
)

TEMPLATE_Z = "template_z"
SIGN_FLIP = "sign_flip"


@dataclass(frozen=True)
class TotalsTest:
    """One contrast's registered test, or the reason it has none."""

    scenarios: int
    templates: int
    discordant: int
    estimate: float | None
    """The mean contribution per scenario, a proportion: the contrast on the probability scale."""
    p_value: float | None
    method: str
    warning: str


def template_totals(paired: Paired, template_of: Mapping[str, str]) -> dict[str, Fraction]:
    """Each template's total contribution, over the scenarios the contrast could pair."""
    totals: dict[str, Fraction] = {}
    for scenario_id, value in zip(paired.scenario_ids, paired.values, strict=True):
        template = template_of[scenario_id]
        totals[template] = totals.get(template, Fraction(0)) + value
    return totals


def totals_test(
    paired: Paired,
    template_of: Mapping[str, str],
    *,
    disagreement: int = DISAGREEMENT,
) -> TotalsTest:
    """The two-sided test on per-template totals, exact when few scenarios disagree."""
    totals = template_totals(paired, template_of)
    estimate = paired.mean if paired.values else None
    found = TotalsTest(
        scenarios=len(paired.values),
        templates=len(totals),
        discordant=paired.discordant,
        estimate=estimate,
        p_value=None,
        method="",
        warning="",
    )
    if len(totals) < MIN_CLUSTERS:
        return replace(
            found,
            warning=f"{len(totals)} templates pair, fewer than the {MIN_CLUSTERS} a "
            "template-level test needs",
        )
    warning = ""
    if switches(paired.discordant, disagreement):
        try:
            flipped = sign_flip(Paired(tuple(totals.values()), tuple(totals), ()))
        except PermutationError as error:
            warning = f"the exact test did not run ({error}), so the normal test is reported"
        else:
            return replace(found, p_value=flipped.p_value, method=SIGN_FLIP)
    return replace(
        found, p_value=normal_p_value(list(totals.values())), method=TEMPLATE_Z, warning=warning
    )


def normal_p_value(totals: list[Fraction]) -> float:
    """`|sum| / sqrt(k * sample variance)` against the standard normal, in exact arithmetic up to
    the last step."""
    count = len(totals)
    total = sum(totals, Fraction(0))
    mean = total / count
    variance = sum(((one - mean) ** 2 for one in totals), Fraction(0)) / (count - 1)
    if variance == 0:
        return 0.0 if total != 0 else 1.0
    z = abs(float(total)) / math.sqrt(count * float(variance))
    return math.erfc(z / math.sqrt(2))
