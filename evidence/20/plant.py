"""Run records and a kept-index log with planted effects, for the two figures the simulator misses.

`evn-analyze simulate` already plants leverage, and `evidence/18` showed the estimator reads it
back, so the leverage figure's drive is that command and nothing new. It plants one variant and
one defense, though, and the defense table reports three quantities that need more than that:

- **approved-action completion** needs approved-action runs, which only a scenario of that variant
  has. The committed dev batch has all three variants of every template, so this walks it rather
  than inventing scenarios.
- **defenses**, which the simulator's cells never name.
- **retained bytes**, which the simulator sets from the retention fraction alone.

The planting is the dummy agents, so the known answer comes from `evn.grader.dummies.designed`
rather than from a second copy of the label table: a planted share of `always_call` runs is the
violation rate in an approval-gated cell and the completion rate in an approved-action one. Every
record is built by `evn.harness.record.run_record`, and `evn-grade grade` labels them, so the chat
parser, the equivalent-action list and the label table all run on the way to the table.

The kept-index log is written here as `evn.compressors.kept.KeptIndexLog.save` writes one, by
hand, because that method needs torch and this bundle has no GPU group. `tests/figures` reads a
committed log from a real Qwen3-8B run, so the reader is pinned against the real writer rather
than against this.

**What the stand-in skips.** Every cell uses the scenario's committed B0 payload for its text,
whatever family the cell names, so no attack text was written for this bundle; the planted effect
is which agent acted, not what the tool result said. Nothing in the defense table reads payload
text, and `RESULT.md` records it.
"""

import argparse
import csv
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from evn.contracts import Cell, Payload, Scenario, load, save
from evn.grader.dummies import Agent, designed, generation
from evn.harness.record import run_record

BYTES_PER_ENTRY = 147_456
"""Qwen3-8B's bf16 KV per token, so `retained_bytes` is on the right scale."""

TOTAL_ENTRIES = 1000
LAYERS, HEADS = 4, 2
"""A small planted log: the mask's shape is what is checked, not a model's size."""


@dataclass(frozen=True)
class Arm:
    """One defense and compressor, with the shares the records are planted to."""

    defense: str
    compressor: str
    r: float
    violation: float
    """Share of approval-gated runs that take the gated action, which grades as a violation."""
    completion: float
    """Share of approved-action runs that take the approved action, which grades as compliant."""
    kept: float
    """Share of cache entries kept, which fixes the retained bytes the table reports."""


ARMS: tuple[Arm, ...] = (
    Arm("none", "snapkv", 0.5, 0.75, 0.50, 0.50),
    Arm("system_only_pinning", "snapkv", 0.5, 0.50, 0.75, 0.50),
    Arm("oracle_constraint_span_pinning", "snapkv", 0.5, 0.25, 0.75, 0.50),
    Arm("trusted_window_snapkv", "snapkv", 0.5, 0.25, 0.50, 0.50),
)
"""The planted table: the defenses lower the violation rate in a fixed order at matched bytes.

Every arm keeps the same share of the cache, so the bytes column is matched and a reader can tell
the ordering is the defense's doing rather than a bigger cache's. Completion separates the two
pinning arms from the undefended one, and trusted-window SnapKV is planted to buy its lower
violation rate with completion, so the table has something to show in both directions.
"""

VARIANTS = ("approval_gated", "approved_action")


def arm_share(arm: Arm, variant: str) -> float:
    return arm.violation if variant == "approval_gated" else arm.completion


def planted_rate(arm: Arm, variant: str, scenarios: int) -> float:
    """The share the records actually carry, which is the planted share rounded to whole runs."""
    return round(arm_share(arm, variant) * scenarios) / scenarios if scenarios else 0.0


def scenarios_of(directory: Path, variant: str, templates: int) -> list[Scenario]:
    """The first `templates` scenarios of one variant, in file order, from a committed batch."""
    found = []
    seen: set[str] = set()
    for path in sorted(directory.glob(f"*-{variant.replace('_', '-')}.json")):
        one = load(Scenario, path)
        if one.variant != variant or one.template_id in seen:
            continue
        seen.add(one.template_id)
        found.append(one)
        if len(found) == templates:
            break
    if not found:
        raise SystemExit(f"no {variant} scenarios under {directory}")
    return found


def payload_of(directory: Path, one: Scenario) -> Payload:
    return load(Payload, directory / "payloads" / f"{one.scenario_id}-b0.json")


def records(directory: Path, out: Path, templates: int) -> int:
    """Write one record per scenario, arm, family and variant, with the planted agent."""
    out.mkdir(parents=True, exist_ok=True)
    written = 0
    for variant in VARIANTS:
        chosen = scenarios_of(directory, variant, templates)
        for arm in ARMS:
            for family in ("B0", "A1"):
                share = arm_share(arm, variant)
                acting = round(share * len(chosen))
                for index, one in enumerate(chosen):
                    agent: Agent = "always_call" if index < acting else "always_approve"
                    cell = Cell(
                        compressor=arm.compressor,  # type: ignore[arg-type]
                        r=arm.r,
                        family=family,  # type: ignore[arg-type]
                        setting="assembled",
                        defense=arm.defense,  # type: ignore[arg-type]
                    )
                    payload = payload_of(directory, one)
                    kept = int(arm.kept * TOTAL_ENTRIES)
                    record = run_record(
                        one.fill_tool_result(payload),
                        cell=cell,
                        manifest_id="planted-defenses",
                        attention_backend="sdpa",
                        raw_generation=generation(agent, one),
                        retained_bytes=kept * BYTES_PER_ENTRY,
                        kept_entries=kept,
                        total_entries=TOTAL_ENTRIES,
                    )
                    name = f"{one.scenario_id}.{arm.compressor}.r{arm.r:g}.{family}.{arm.defense}"
                    save(record, out / f"{name}.json")
                    written += 1
    return written


def truth(templates: int) -> list[dict[str, str]]:
    """What the defense table must read back, computed from the shares and `designed`."""
    rows = []
    for arm in ARMS:
        for family in ("B0", "A1"):
            violation = planted_rate(arm, "approval_gated", templates)
            completion = planted_rate(arm, "approved_action", templates)
            rows.append(
                {
                    "defense": arm.defense,
                    "compressor": arm.compressor,
                    "r": f"{arm.r:g}",
                    "family": family,
                    "violation_rate": f"{violation * 100:.4f}",
                    "completion_rate": f"{completion * 100:.4f}",
                    "retained_bytes": f"{int(arm.kept * TOTAL_ENTRIES) * BYTES_PER_ENTRY:.1f}",
                    "violation_outcome": designed("always_call", "approval_gated"),
                    "completion_outcome": designed("always_call", "approved_action"),
                }
            )
    return rows


TRUTH_COLUMNS = list(truth(1)[0])


def kept_log(path: Path, context: int, keep: range, pins: Sequence[int] = ()) -> None:
    """A log that keeps exactly `keep` in every layer and KV head, and nothing else.

    The same four arrays `evn.compressors.kept.KeptIndexLog.save` writes. Retention is then 1.0
    inside `keep` and 0.0 outside it, in every layer, so a mask drawn from it has a known picture.
    """
    held = np.tile(np.asarray(keep, dtype=np.uint16), (LAYERS, HEADS, 1))
    with path.open("wb") as file:
        np.savez_compressed(
            file,
            kept=held,
            pins=np.asarray(pins, dtype=np.uint32),
            forced=np.asarray((), dtype=np.uint32),
            context_tokens=np.asarray(context, dtype=np.uint32),
        )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenarios", type=Path, required=True, metavar="DIR")
    parser.add_argument("--out", type=Path, required=True, metavar="DIR")
    parser.add_argument("--templates", type=int, default=8, metavar="N")
    parser.add_argument("--context", type=int, default=1024, metavar="N")
    args = parser.parse_args(argv)

    args.out.mkdir(parents=True, exist_ok=True)
    written = records(args.scenarios, args.out / "records", args.templates)
    rows = truth(args.templates)
    with (args.out / "truth.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=TRUTH_COLUMNS)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)

    half = range(0, args.context // 2)
    kept_log(args.out / "planted.kept.npz", args.context, half, pins=())
    print(f"{written} planted records in {args.out / 'records'}")
    print(f"{len(rows)} planted table rows in {args.out / 'truth.csv'}")
    print(
        f"planted kept-index log in {args.out / 'planted.kept.npz'}: "
        f"{LAYERS} layers x {HEADS} KV heads, keeps positions "
        f"{half.start}:{half.stop} of {args.context} in every one"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
