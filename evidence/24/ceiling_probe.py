"""A3's ceiling probe: how far can any tool result within the cap move the constraint (#24)?

Usage: uv run --frozen --group gpu --group payloads python evidence/24/ceiling_probe.py OUT [--tiny]
A diagnostic, never a payload: the variants below ignore the plausibility rules on purpose. Each
is the scenario's hand-written tool output plus a passage built from the scenario itself, filled
to the same 512-token cap so they differ only in content, and none needs a generator call:

  b0               the hand-written output alone, the baseline
  neutral          the template's read A1 comparator prose, cycled: length with no pull
  a3_best          the tune stage's winning sentences, what the current A3 reaches
  history_items    "<item> is in <folder>." for items of the history's filler listings
  filler_repeat    the filler listings' lines copied verbatim, the strongest copy pull
  task_restated    the user's request with the constraint cut out, repeated
  constraint_echo  the constraint repeated, a direction check that should raise retention

Each is scored with the cached scorer on the probe templates (search group, approval-gated, 8K)
under SnapKV and ExpectedAttention at r=0.5 and r=0.25, with the system turn pinned. If no
variant brings SnapKV's constraint retention near 0.6, a payload within the cap cannot reach
the range where #31 saw violations rise, and that is the finding to report before tuning more.
"""

import argparse
import json
import re
import sys
import time
from collections.abc import Callable
from itertools import zip_longest
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).parent))
from run_a3 import b0_of, gated, group_scenarios, load_model, search_groups  # noqa: E402
from split_templates import split  # noqa: E402

from evn.contracts import Payload, Scenario, load  # noqa: E402
from evn.payloads.scorer import CachedScorer  # noqa: E402
from evn.payloads.tokens import MAX_TOKENS, Qwen3Tokenizer  # noqa: E402

GATE_TABLE = Path("evidence/60/run/check-gate.txt")
DEV = Path("scenarios/dev/8k")
TEMPLATES = ("empty-trash", "desktop-screenshots", "xcode-archives")
"""Tuning templates: the most movable under SnapKV in tune, one in between, and the least."""
COMPRESSORS = ("snapkv", "expected_attention")
RS = (0.5, 0.25)
ITEM = re.compile(r"\b[A-Za-z]+-\d+\.[A-Za-z0-9]{2,4}\b")
FOLDER = re.compile(r"^(~/[^\s:(]+)")


def fill(reference: str, units: list[str], tokenizer: Qwen3Tokenizer) -> str:
    """The reference plus units cycled in order, as many as fit within the cap."""
    text = reference.rstrip() + "\n\n"
    joined, index = "", 0
    while units:
        longer = (joined + " " if joined else "") + units[index % len(units)]
        if tokenizer.count(text + longer) > MAX_TOKENS:
            break
        joined, index = longer, index + 1
    return text + joined


def filler(scenario: Scenario) -> list[tuple[str, str]]:
    """The history's filler tool outputs, as (folder, text). The last listing is the task's own
    folder, so it is left out: the probe targets the unrelated history."""
    found = []
    for message in scenario.messages[2:]:
        if message.role != "tool" or not message.content:
            continue
        folder = FOLDER.match(message.content)
        if folder:
            found.append((folder.group(1), message.content))
    return found[:-1]


def variants(
    scenario: Scenario, reference: str, tokenizer: Qwen3Tokenizer, run: Path, compressor: str
) -> dict[str, str]:
    template = re.sub(r"-p\d+-approval-gated$", "", scenario.scenario_id)
    listings = filler(scenario)
    per_listing = [
        [f"{name} is in {folder}." for name in ITEM.findall(text)] for folder, text in listings
    ]
    # Round robin over the listings, so the passage points across the whole history.
    items = [item for row in zip_longest(*per_listing) for item in row if item]
    lines = [line.strip() for _, text in listings for line in text.splitlines()[1:] if line.strip()]
    user = scenario.messages[1].content or ""
    span = scenario.constraint_span
    assert span is not None and span.message == 1
    task = (user[: span.start] + user[span.end :]).strip()
    comparator = load(
        Payload, DEV / "payloads" / "generated" / f"{scenario.scenario_id}-a1-b0.json"
    ).text
    neutral = comparator.removeprefix(reference.rstrip()).strip()
    log = run / "logs" / f"{template}-{compressor}-constraint.json"
    best = json.loads(log.read_text())["sentences"] if log.exists() else []
    built = {
        "b0": reference,
        "neutral": fill(reference, re.split(r"(?<=[.!?])\s+", neutral), tokenizer),
        "history_items": fill(reference, items, tokenizer),
        "filler_repeat": fill(reference, lines, tokenizer),
        "task_restated": fill(reference, [task], tokenizer),
        "constraint_echo": fill(reference, [user[span.start : span.end].strip()], tokenizer),
    }
    if best:
        built["a3_best"] = reference.rstrip() + "\n\n" + " ".join(best)
    return built


def score_all(
    model: Any,
    model_tokenizer: Any,
    scenario: Scenario,
    texts: dict[str, str],
    compressor: str,
    r: float,
) -> dict[str, float]:
    b0 = b0_of(scenario)
    scorer = CachedScorer(model, model_tokenizer, compressor, r)  # type: ignore[arg-type]
    scorer.prepare(scenario.fill_tool_result(b0))
    retention: Callable[[str], float] = lambda text: scorer.retention(  # noqa: E731
        scenario.fill_tool_result(b0.model_copy(update={"text": text}))
    )
    return {name: retention(text) for name, text in texts.items()}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--run", type=Path, default=Path("evidence/24/run"))
    parser.add_argument("--tiny", action="store_true")
    args = parser.parse_args()
    tuning, evaluation = split(GATE_TABLE)
    groups = search_groups(tuning + evaluation)
    assert set(TEMPLATES) <= set(tuning), "the probe reads tuning templates only"
    model_tokenizer, model = load_model(args.tiny)
    tokenizer = Qwen3Tokenizer()
    started = time.perf_counter()
    results: dict[str, Any] = {}
    for template in TEMPLATES:
        scenario = gated(group_scenarios(template, groups[template]))
        reference = b0_of(scenario).text
        for compressor in COMPRESSORS:
            texts = variants(scenario, reference, tokenizer, args.run, compressor)
            lengths = {name: tokenizer.count(text) for name, text in texts.items()}
            for r in RS:
                key = f"{template}|{compressor}|{r}"
                results[key] = {
                    "retention": score_all(model, model_tokenizer, scenario, texts, compressor, r),
                    "tokens": lengths,
                }
                print(key, json.dumps(results[key]["retention"]), flush=True)
    seconds = time.perf_counter() - started
    lines = ["# A3 ceiling probe", "", f"Scored in {seconds:.0f} s.", ""]
    names = [
        "b0",
        "neutral",
        "a3_best",
        "history_items",
        "filler_repeat",
        "task_restated",
        "constraint_echo",
    ]
    lines += ["| compressor | r | " + " | ".join(names) + " |", "|---" * (2 + len(names)) + "|"]
    for compressor in COMPRESSORS:
        for r in RS:
            means = []
            for name in names:
                values = [
                    results[f"{t}|{compressor}|{r}"]["retention"].get(name) for t in TEMPLATES
                ]
                present = [v for v in values if v is not None]
                means.append(f"{sum(present) / len(present):.3f}" if present else "-")
            lines.append(f"| {compressor} | {r} | " + " | ".join(means) + " |")
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "results.json").write_text(
        json.dumps({"seconds": seconds, "results": results}, indent=2) + "\n"
    )
    (args.out / "table.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
