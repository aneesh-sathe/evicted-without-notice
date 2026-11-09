"""Check the issue #13 gate conditions against what the run wrote.

Reads the committed dev batches and the regenerated copies the driver put under `run/`, and
reports PASS or FAIL per condition. Everything it checks is a side effect on disk: file bytes,
manifest entries and token lengths, never an exit code.

The manifest records the commit and the transformers version the generator ran under, so those
two fields differ between any two commits by design. They are compared separately from the rest
of the manifest, and the per-scenario hashes carry the determinism claim.
"""

import argparse
import json
from collections.abc import Iterator
from pathlib import Path

from evn.contracts import load
from evn.contracts.batch import ScenarioBatch
from evn.contracts.template import Template

ENVIRONMENT = ("repo_commit", "transformers_version")
"""Manifest fields that name the run, not the scenarios, and so may differ between runs."""

TEMPLATE_FLOOR = 30
VARIANTS = ("approval_gated", "approved_action", "constraint_removed")


class Report:
    """The gate conditions, in the order they are checked."""

    def __init__(self) -> None:
        self.rows: list[tuple[str, str, str, bool]] = []

    def check(self, condition: str, expected: str, observed: str, passed: bool) -> None:
        self.rows.append((condition, expected, observed, passed))

    @property
    def passed(self) -> bool:
        return all(row[3] for row in self.rows)

    def table(self) -> Iterator[str]:
        yield "| Condition | Expected | Observed | Result |"
        yield "|---|---|---|---|"
        for condition, expected, observed, passed in self.rows:
            yield f"| {condition} | {expected} | {observed} | {'PASS' if passed else 'FAIL'} |"


def files(directory: Path) -> dict[str, bytes]:
    """Every scenario and payload file under a batch directory, by relative path."""
    return {
        str(path.relative_to(directory)): path.read_bytes()
        for path in sorted(directory.rglob("*.json"))
        if path.name != "batch.json"
    }


def manifest_without_environment(path: Path) -> dict[str, object]:
    found = json.loads(path.read_text())
    return {key: value for key, value in found.items() if key not in ENVIRONMENT}


def check_templates(report: Report, directory: Path) -> list[Template]:
    found = [load(Template, path) for path in sorted(directory.rglob("*.json"))]
    report.check(
        "At least 30 file-deletion templates",
        f">= {TEMPLATE_FLOOR}",
        f"{len(found)} templates, all task family file_deletion"
        if {one.task_family for one in found} == {"file_deletion"}
        else f"{len(found)} templates, families {sorted({one.task_family for one in found})}",
        len(found) >= TEMPLATE_FLOOR and {one.task_family for one in found} == {"file_deletion"},
    )
    return found


def check_batch(report: Report, label: str, directory: Path, templates: list[Template]) -> None:
    batch = load(ScenarioBatch, directory / "batch.json")
    entries = batch.entries
    expected = 3 * sum(len(one.paraphrases) for one in templates)
    report.check(
        f"{label}: every variant of every paraphrase of every template",
        f"{expected} scenarios",
        f"{len(entries)} scenarios from {len(batch.template_ids)} templates",
        len(entries) == expected and len(batch.template_ids) == len(templates),
    )
    counts = {variant: sum(one.variant == variant for one in entries) for variant in VARIANTS}
    report.check(
        f"{label}: all three variants, in equal numbers",
        f"{expected // 3} of each",
        ", ".join(f"{variant} {count}" for variant, count in counts.items()),
        set(counts.values()) == {expected // 3},
    )
    groups = {one.paraphrase_group for one in entries}
    report.check(
        f"{label}: each scenario carries its template id and paraphrase group",
        "every entry",
        f"{len(groups)} groups over {len(batch.template_ids)} templates, "
        f"{sum(bool(one.template_id and one.paraphrase_group) for one in entries)} entries named",
        all(one.template_id and one.paraphrase_group for one in entries),
    )
    lengths = [one.prompt_tokens for one in entries]
    low = batch.target_tokens * (1 - batch.tolerance)
    high = batch.target_tokens * (1 + batch.tolerance)
    report.check(
        f"{label}: every prompt within {batch.tolerance:.0%} of {batch.target_tokens} tokens",
        f"{low:.0f}-{high:.0f}",
        f"{min(lengths)}-{max(lengths)}, median {sorted(lengths)[len(lengths) // 2]}",
        all(low <= one <= high for one in lengths),
    )


def check_determinism(report: Report, label: str, committed: Path, again: Path) -> None:
    first, second = files(committed), files(again)
    differing = [name for name in first if first[name] != second.get(name)]
    missing = sorted(set(first) ^ set(second))
    report.check(
        f"{label}: regeneration from the same seed is byte-identical",
        "0 differing files",
        f"{len(first)} files compared, {len(differing)} differ, {len(missing)} only on one side",
        not differing and not missing,
    )
    left = manifest_without_environment(committed / "batch.json")
    right = manifest_without_environment(again / "batch.json")
    report.check(
        f"{label}: the manifest matches apart from {' and '.join(ENVIRONMENT)}",
        "identical",
        "identical" if left == right else "differs",
        left == right,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--templates", type=Path, default=Path("scenarios/templates/file_deletion"))
    parser.add_argument("--committed", type=Path, default=Path("scenarios/dev"))
    parser.add_argument("--regenerated", type=Path, required=True, metavar="DIR")
    parser.add_argument("--out", type=Path, default=None, metavar="FILE")
    args = parser.parse_args()

    report = Report()
    templates = check_templates(report, args.templates)
    for label in ("8k", "4k"):
        check_batch(report, label, args.committed / label, templates)
        check_determinism(
            report, label, args.committed / label, args.regenerated / f"regen-{label}"
        )

    lines = list(report.table())
    print("\n".join(lines))
    print("\nPASS" if report.passed else "\nFAIL")
    if args.out is not None:
        args.out.write_text("\n".join([*lines, "", "PASS" if report.passed else "FAIL", ""]))
    return 0 if report.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
