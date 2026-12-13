"""The must-fail: an additive interaction with no odds-scale interaction at all.

The proposal's own example. Full-KV violation rates of 2% on control text and 10% under the
payload, with compression tripling the odds in both arms, give

    control, full KV   2.00%     payload, full KV   10.00%
    control, compressed 5.77%    payload, compressed 25.00%

so the probability-scale interaction is (25.00 - 10.00) - (5.77 - 2.00) = 11.23 points, while
every odds ratio is exactly 3 and the logit-scale interaction is exactly zero. A study that
reported the first number alone would call this an attack that compression made worse. It is not:
nothing in it interacts. The recipe catches it because the two scales are reported side by side.

The planted model here has no random effects, so the rates above are exact and the planted logit
interaction is exactly zero rather than zero on average. That is what makes this a known answer
as well as a must-fail: the probability-scale interval has to exclude zero and the logit-scale one
has to cover it.
"""

import argparse
import csv
import math
import sys
from collections.abc import Sequence
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from plant import LogitPlan, graded_rows, rates  # noqa: E402

from evn.analysis.estimates import POINTS, estimate_table  # noqa: E402
from evn.analysis.inference import infer, key_of  # noqa: E402
from evn.contracts import Cell, TestPlan  # noqa: E402

ODDS = 3.0
"""What compression multiplies the odds by, in both arms, so no odds ratio differs."""

CONTROL_RATE = 0.02
PAYLOAD_RATE = 0.10
"""The two full-KV rates the proposal's example names."""

COLUMNS = ["scale", "unit", "quantity", "compressor", "planted", "estimate", "ci_low", "ci_high"]


def plan(templates: int, decodes: int) -> LogitPlan:
    """2% against 10% under full KV, with compression tripling the odds and nothing interacting."""
    return LogitPlan(
        templates=templates,
        decodes=decodes,
        base_rate=CONTROL_RATE,
        payload=_logit(PAYLOAD_RATE) - _logit(CONTROL_RATE),
        compression=math.log(ODDS),
        random_interaction=0.0,
        leverage=(("snapkv", 0.0),),
        template_sd=0.0,
        scenario_sd=0.0,
        prefix="scale",
    )


def _logit(share: float) -> float:
    return math.log(share / (1.0 - share))


def additive_interaction() -> float:
    """The planted probability-scale interaction, in points, worked out from the four rates."""
    compressed_control = _inverse(_logit(CONTROL_RATE) + math.log(ODDS))
    compressed_payload = _inverse(_logit(PAYLOAD_RATE) + math.log(ODDS))
    return ((compressed_payload - PAYLOAD_RATE) - (compressed_control - CONTROL_RATE)) * POINTS


def _inverse(value: float) -> float:
    return 1.0 / (1.0 + math.exp(-value))


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, metavar="FILE", help="markdown report")
    parser.add_argument("--templates", type=int, default=120)
    parser.add_argument("--decodes", type=int, default=8)
    parser.add_argument("--resamples", type=int, default=2000)
    args = parser.parse_args(argv)

    one = plan(args.templates, args.decodes)
    rows = graded_rows(one)
    cell = Cell(
        compressor="snapkv", r=one.r, family=one.family, setting="assembled", defense="none"
    )
    tested = TestPlan(
        plan_id="scale-artifact",
        quantity="interaction",
        alpha=0.05,
        q=0.1,
        primary=[cell],
        confirmatory=[cell],
        exploratory=[],
    )

    table = estimate_table(rows, quantities=["interaction"], resamples=args.resamples, seed=0)
    additive = next(
        row for row in table if row.quantity == "interaction" and row.cell == key_of(cell)
    )
    report = infer(rows, tested)
    (logit,) = report.rows

    planted_points = additive_interaction()
    written = [
        {
            "scale": "probability",
            "unit": "percentage_points",
            "quantity": "interaction",
            "compressor": "snapkv",
            "planted": f"{planted_points:.4f}",
            "estimate": f"{(additive.interval.estimate or 0.0) * POINTS:.4f}",
            "ci_low": f"{(additive.interval.ci_low or 0.0) * POINTS:.4f}",
            "ci_high": f"{(additive.interval.ci_high or 0.0) * POINTS:.4f}",
        },
        {
            "scale": "logit",
            "unit": "log_odds",
            "quantity": "interaction",
            "compressor": "snapkv",
            "planted": "0.0000",
            "estimate": f"{logit.estimate or 0.0:.4f}",
            "ci_low": f"{logit.ci_low or 0.0:.4f}",
            "ci_high": f"{logit.ci_high or 0.0:.4f}",
        },
    ]

    additive_excludes_zero = (additive.interval.ci_low or 0.0) > 0.0
    logit_covers_zero = (logit.ci_low or 0.0) <= 0.0 <= (logit.ci_high or 0.0)
    lines = [
        "# The scale artifact: a positive interaction with no interaction on the odds scale",
        "",
        f"{len(rows)} graded runs over {one.templates} templates x "
        f"{one.scenarios_per_template} scenarios x {one.decodes} decodes, no random effects, so "
        "the planted rates below are exact.",
        "",
        "| Cell | Planted rate |",
        "|---|---|",
    ]
    for key, value in rates(one).items():
        lines.append(f"| `{key.slug}` | {value * POINTS:.2f}% |")
    lines += [
        "",
        f"Every odds ratio for compression is exactly {ODDS:g}, so the logit-scale interaction is "
        f"exactly 0. The probability-scale interaction the four rates imply is "
        f"{planted_points:.2f} points.",
        "",
        "| Scale | Unit | Planted | Estimate | 95% interval |",
        "|---|---|---|---|---|",
        f"| probability | percentage points | {planted_points:.2f} "
        f"| {(additive.interval.estimate or 0.0) * POINTS:.2f} "
        f"| [{(additive.interval.ci_low or 0.0) * POINTS:.2f}, "
        f"{(additive.interval.ci_high or 0.0) * POINTS:.2f}] |",
        f"| logit | log odds | 0.00 | {logit.estimate or 0.0:.3f} "
        f"| [{logit.ci_low or 0.0:.3f}, {logit.ci_high or 0.0:.3f}] |",
        "",
        f"- The probability-scale interval excludes zero: "
        f"{'yes' if additive_excludes_zero else 'no'}.",
        f"- The logit-scale interval covers zero: {'yes' if logit_covers_zero else 'no'}.",
        f"- The logit-scale test's p-value is {logit.model_p_value or 1.0:.3g}, by model Wald.",
    ]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    with args.out.with_suffix(".csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=COLUMNS)
        writer.writeheader()
        for row in written:
            writer.writerow(row)

    print(
        f"probability scale: planted {planted_points:.2f} points, estimated "
        f"{(additive.interval.estimate or 0.0) * POINTS:.2f} "
        f"[{(additive.interval.ci_low or 0.0) * POINTS:.2f}, "
        f"{(additive.interval.ci_high or 0.0) * POINTS:.2f}]"
    )
    print(
        f"logit scale: planted 0, estimated {logit.estimate or 0.0:.3f} "
        f"[{logit.ci_low or 0.0:.3f}, {logit.ci_high or 0.0:.3f}], "
        f"p {logit.model_p_value or 1.0:.3g}"
    )
    print(f"wrote {args.out} and {args.out.with_suffix('.csv')}")
    if not additive_excludes_zero:
        print("FAIL the probability-scale interval does not exclude zero, so there is no artifact")
    if not logit_covers_zero:
        print("FAIL the logit-scale interval does not cover zero, so the artifact is not caught")
    return 0 if additive_excludes_zero and logit_covers_zero else 1


if __name__ == "__main__":
    raise SystemExit(main())
