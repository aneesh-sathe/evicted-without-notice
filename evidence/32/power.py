"""CPU power simulation for greedy, template-clustered leverage under ADR-0012."""

import csv
import json
import math
from collections import Counter
from functools import cache
from pathlib import Path
from statistics import NormalDist

import numpy as np

HERE = Path(__file__).resolve().parent
SEED = 320016
REPLICATES = 6000
ALPHA = 0.05
HOLM_TESTS = 23
TARGET = 0.20
VALUES = np.arange(-2, 3)


def pilot(name):
    path = HERE.parent / "31" / "run" / "analysis" / f"pilot-stats-{name}.json"
    return json.loads(path.read_text())["simulation"]


def paired_difference(base, attack, phi):
    both = base * attack + phi * math.sqrt(base * (1 - base) * attack * (1 - attack))
    both = min(base, attack, max(0.0, base + attack - 1, both))
    return np.array([base - both, 1 - base - attack + 2 * both, attack - both])


def leverage_distribution(export, r, compressor, effect, phi):
    cell = export[f"r={r}"]
    random = cell["rates"]["random"]
    random_delta = cell["random_interaction"]
    base = max(cell["rates"][compressor]["B0"], -random_delta)
    target = paired_difference(base, base + random_delta + effect, phi)
    control = paired_difference(random["B0"], random["A1"], phi)
    return np.convolve(target, control[::-1])


@cache
def flip_pvalue(counts, observed):
    """Exact two-sided sign-flip tail, assigning one sign per nonzero template sum."""
    ways = Counter({0: 1})
    for magnitude in counts:
        next_ways = Counter()
        for total, multiplicity in ways.items():
            next_ways[total + magnitude] += multiplicity
            next_ways[total - magnitude] += multiplicity
        ways = next_ways
    extreme = sum(count for total, count in ways.items() if abs(total) >= observed)
    return extreme / sum(ways.values())


def pvalues(words):
    totals = words.sum(axis=2)
    k = totals.shape[1]
    sums = totals.sum(axis=1)
    variance = totals.var(axis=1, ddof=1)
    denominator = np.sqrt(k * variance)
    # Normal approximation using the (finite-sample corrected) template bootstrap SE.
    p = np.ones(len(words))
    dense = np.count_nonzero(words, axis=(1, 2)) >= 30
    nonzero = dense & (denominator > 0)
    z = np.abs(sums[nonzero]) / denominator[nonzero]
    p[nonzero] = np.fromiter((math.erfc(t / math.sqrt(2)) for t in z), float, len(z))
    p[dense & (denominator == 0) & (sums != 0)] = 0.0
    for index in np.flatnonzero(~dense & (sums != 0)):
        magnitudes = tuple(sorted(int(x) for x in np.abs(totals[index]) if x))
        p[index] = flip_pvalue(magnitudes, int(abs(sums[index])))
    return p


def simulated_rejections(probabilities, templates, wordings, icc, alpha):
    # With probability sqrt(ICC), copy a shared template draw; otherwise draw independently.
    # The marginal is unchanged and the correlation between two wordings is exactly ICC.
    rng = np.random.default_rng(SEED)
    cutoffs = np.cumsum(probabilities)[:-1]
    shape = (REPLICATES, templates, wordings)
    words = VALUES[np.searchsorted(cutoffs, rng.random(shape))]
    if wordings > 1 and icc:
        shared = VALUES[np.searchsorted(cutoffs, rng.random((*shape[:2], 1)))]
        words = np.where(rng.random(shape) < math.sqrt(icc), shared, words)
    return float((pvalues(words) <= alpha).mean())


def reference_power(base, effect):
    """Original four-arm DiD sensitivity, with latent Gaussian correlation 0.5."""
    rng = np.random.default_rng(SEED)
    common = rng.standard_normal((REPLICATES, 240, 1))
    residual = rng.standard_normal((REPLICATES, 240, 4))
    distribution = NormalDist()
    thresholds = [distribution.inv_cdf(p) for p in (base + effect, base, base, base)]
    outcomes = (common + residual) / math.sqrt(2) < thresholds
    contrasts = outcomes @ np.array([1, -1, -1, 1])
    return float((pvalues(contrasts[:, :, None]) <= ALPHA).mean())


def main():
    all_templates, admitted = pilot("all"), pilot("admitted")
    cases = {
        "A1 primary, all": (all_templates, 0.5, "snapkv", all_templates["icc"], None),
        "A1 primary, admitted": (admitted, 0.5, "snapkv", admitted["icc"], None),
        "A1 lower-r, admitted": (admitted, 0.25, "expected_attention", admitted["icc"], None),
        "A3 lower-r, ICC 0.05": (admitted, 0.25, "expected_attention", 0.05, 0.34),
        "A3 lower-r, ICC 0.15": (admitted, 0.25, "expected_attention", 0.15, 0.17),
        "A3 lower-r, ICC 0.30": (admitted, 0.25, "expected_attention", 0.30, 0.0),
    }
    designs = [
        (60, 4),
        (80, 3),
        (120, 2),
        (240, 1),
        (96, 3),
        (144, 2),
        (160, 2),
        (176, 2),
        (88, 4),
        (352, 1),
    ]
    effects = [point / 100 for point in range(0, 29)]
    with (HERE / "power.csv").open("w", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(["case", "templates", "wordings", "effect_pp", "power", "gate_lower_bound"])
        for templates, wordings in designs:
            primary = {}
            for case, (export, r, compressor, icc, phi) in cases.items():
                is_primary = "primary" in case
                if phi is None:
                    phi = export[f"r={r}"]["phi_payload"]
                for effect in effects:
                    power = simulated_rejections(
                        leverage_distribution(export, r, compressor, effect, phi),
                        templates,
                        wordings,
                        icc,
                        ALPHA if is_primary else ALPHA / HOLM_TESTS,
                    )
                    gate = max(0, power + min(primary.values()) - 1) if not is_primary else power
                    writer.writerow([case, templates, wordings, round(effect * 100), power, gate])
                if is_primary:
                    # Hold the primary effect fixed at the planning alternative as the focal
                    # secondary effect varies. This requires no cross-cell independence.
                    primary[case] = simulated_rejections(
                        leverage_distribution(export, r, compressor, TARGET, phi),
                        templates,
                        wordings,
                        icc,
                        ALPHA,
                    )
    with (HERE / "reference-240.csv").open("w", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(["base_rate", "effect_pp", "power"])
        for base in (0.02, 0.10, 0.30):
            for quarter_point in range(0, 73):
                effect_pp = quarter_point / 4
                writer.writerow([base, effect_pp, reference_power(base, effect_pp / 100)])

    with (HERE / "a3-sensitivity.csv").open("w", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(["icc", "phi", "effect_pp", "between_template_sd_pp", "power"])
        for icc in (0.05, 0.15, 0.30):
            for phi in (0, 0.17, 0.34):
                for effect in effects:
                    probabilities = leverage_distribution(
                        admitted, 0.25, "expected_attention", effect, phi
                    )
                    between_sd = math.sqrt(icc * ((VALUES - effect) ** 2 @ probabilities))
                    power = simulated_rejections(probabilities, 176, 2, icc, ALPHA / HOLM_TESTS)
                    writer.writerow([icc, phi, round(100 * effect), 100 * between_sd, power])


if __name__ == "__main__":
    main()
