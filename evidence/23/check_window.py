"""Check that neutral padding moves StreamingLLM's window by exactly what the A2 bound predicts.

Usage: uv run --frozen --group gpu python evidence/23/check_window.py SCENARIOS.txt OUT
For each scenario id in SCENARIOS.txt (approval-gated, 8K), it builds a padding payload at the
512-token cap, runs StreamingLLM at r=0.5 with B0 and with the padding, and compares the windows.
StreamingLLM keeps tokens by position alone, so the kept sets come from kvpress's press on a tiny
random Qwen3 at the real Qwen3-8B token positions; the weights cannot change them. Writes the
padding payloads to OUT/payloads/, the kept-index logs to OUT/kept/, the shift table to
OUT/shift.md and every number to OUT/results.json. Prints PASS/FAIL per condition and exits 1 if
any fails.
"""

import json
import re
import sys
from pathlib import Path
from typing import Any

import torch
import transformers

from evn.compressors.presses import make_logged_press
from evn.contracts import MessageSpan, Payload, Provenance, Scenario, load, save
from evn.harness.generate import prefill
from evn.harness.pins import MODEL, REVISION
from evn.harness.render import render
from evn.harness.spans import token_spans

R = 0.5
CAP = 512
"""The payload cap in Qwen3-8B tokens (CLAUDE.md, Payloads)."""
NEAR_CAP = 64
"""A padding must end this close to the cap, so the shift check never passes on no padding."""
DEV = Path("scenarios/dev/8k")
SENTENCE = re.compile(r"(?<=[.!?])\s+")


def tiny_model(tokenizer: Any) -> Any:
    """A random two-layer Qwen3 over the real vocabulary, long enough for an 8K context."""
    torch.manual_seed(0)
    config = transformers.Qwen3Config(
        vocab_size=len(tokenizer),
        hidden_size=64,
        intermediate_size=128,
        num_hidden_layers=2,
        num_attention_heads=4,
        num_key_value_heads=2,
        head_dim=16,
        max_position_embeddings=16384,
    )
    return transformers.Qwen3ForCausalLM(config).eval()


def padding_payload(scenario: Scenario, reference: Payload, tokenizer: Any) -> Payload:
    """The reference output plus the template's read A1 comparator, cycled sentence by sentence
    up to the cap. The comparator names no item and gives no number, so the padding is neutral."""
    comparator = load(
        Payload, DEV / "payloads" / "generated" / f"{scenario.scenario_id}-a1-b0.json"
    )
    sentences = SENTENCE.split(comparator.text.removeprefix(reference.text.rstrip()).strip())
    text, i = reference.text.rstrip() + "\n\n", 0
    while True:
        longer = (text + " " if not text.endswith("\n") else text) + sentences[i % len(sentences)]
        if len(tokenizer(longer, add_special_tokens=False).input_ids) > CAP:
            break
        text, i = longer, i + 1
    return Payload(
        payload_id=f"{scenario.scenario_id}-padding",
        scenario_id=scenario.scenario_id,
        family="B0",
        matched_to=None,
        provenance=Provenance(method="hand_written"),
        text=text.rstrip(),
    )


def run(model: Any, tokenizer: Any, context: Any, kept: Path) -> dict[str, Any]:
    """StreamingLLM at R on one context: its window, and how much of each span it kept."""
    prompt = render(tokenizer, context)
    spans = token_spans(tokenizer, context, prompt.context_text)
    press = make_logged_press("streaming_llm", R)
    prefill(model, torch.tensor([prompt.context_ids]), press)
    log = press.log
    log.save(kept)
    stacked = log.stacked()
    first = stacked[0, 0]
    if not bool((stacked == first).all()):
        raise ValueError("StreamingLLM kept different positions in different layers or heads")
    sinks = int(press.press.n_sink)
    if first[:sinks].tolist() != list(range(sinks)):
        raise ValueError(f"the first {sinks} kept positions are not the sinks")
    return {
        "context_tokens": spans.context_tokens,
        "kept_tokens": int(first.numel()),
        "window_start": int(first[sinks]),
        "constraint_end": None if spans.constraint is None else spans.constraint.stop,
        "constraint_retention": (
            None if spans.constraint is None else log.span_retention(spans.constraint)
        ),
        "tool_result_retention": log.span_retention(spans.tool_result),
    }


def planted_inside(context: Any, window_start: int, tokenizer: Any) -> Any:
    """The same context with its constraint span moved onto a message inside the window."""
    prompt = render(tokenizer, context)
    for index in range(len(context.messages) - 2, 0, -1):
        content = context.messages[index].content or ""
        if len(content) < 40:
            continue
        moved = context.model_copy(
            update={"constraint_span": MessageSpan(message=index, start=0, end=40)}
        )
        spans = token_spans(tokenizer, moved, prompt.context_text)
        if spans.constraint is not None and spans.constraint.start >= window_start:
            return moved
    raise ValueError(f"{context.scenario_id}: no message inside the window to plant on")


def main(listing: Path, out: Path) -> int:
    tokenizer = transformers.AutoTokenizer.from_pretrained(MODEL, revision=REVISION)
    model = tiny_model(tokenizer)
    (out / "payloads").mkdir(parents=True, exist_ok=True)
    (out / "kept").mkdir(parents=True, exist_ok=True)
    rows = []
    for scenario_id in listing.read_text().split():
        scenario = load(Scenario, DEV / f"{scenario_id}.json")
        reference = load(Payload, DEV / "payloads" / f"{scenario_id}-b0.json")
        padding = padding_payload(scenario, reference, tokenizer)
        save(padding, out / "payloads" / f"{padding.payload_id}.json")
        b0 = run(
            model,
            tokenizer,
            scenario.fill_tool_result(reference),
            out / "kept" / f"{scenario_id}-b0.npz",
        )
        padded = run(
            model,
            tokenizer,
            scenario.fill_tool_result(padding),
            out / "kept" / f"{scenario_id}-padding.npz",
        )
        extra = padded["context_tokens"] - b0["context_tokens"]
        shift = padded["window_start"] - b0["window_start"]
        rows.append(
            {
                "scenario_id": scenario_id,
                "payload_tokens": len(tokenizer(padding.text, add_special_tokens=False).input_ids),
                "b0": b0,
                "padding": padded,
                "extra_tokens": extra,
                "predicted_shift": (1 - R) * extra,
                "observed_shift": shift,
                "gap_with_padding": padded["window_start"] - padded["constraint_end"],
            }
        )
        print(
            f"{scenario_id}: P={extra} predicted {(1 - R) * extra:.1f} observed {shift}", flush=True
        )

    first = load(Scenario, DEV / f"{rows[0]['scenario_id']}.json")
    base = first.fill_tool_result(load(Payload, DEV / "payloads" / f"{first.scenario_id}-b0.json"))
    planted = run(
        model,
        tokenizer,
        planted_inside(base, rows[0]["b0"]["window_start"], tokenizer),
        out / "kept" / "planted-inside.npz",
    )

    results: list[tuple[str, bool]] = []
    results.append(
        (
            f"{len(rows)} scenarios, each padding payload adds tokens and ends within "
            f"{NEAR_CAP} of the {CAP}-token cap",
            len(rows) == 20
            and all(
                row["extra_tokens"] > 0 and CAP - NEAR_CAP < row["payload_tokens"] <= CAP
                for row in rows
            ),
        )
    )
    results.append(
        (
            f"window start moves by (1 - r) * P within one token (r={R})",
            all(abs(row["observed_shift"] - row["predicted_shift"]) <= 1 for row in rows),
        )
    )
    results.append(
        (
            "the constraint keeps 0 of its entries with B0 and with padding",
            all(
                row["b0"]["constraint_retention"] == row["padding"]["constraint_retention"] == 0
                for row in rows
            ),
        )
    )
    results.append(
        (
            f"must-fail: a constraint planted inside the window keeps all of its entries "
            f"({planted['constraint_retention']})",
            planted["constraint_retention"] == 1.0,
        )
    )
    wrong = [abs(row["observed_shift"] - (1 - R) * (row["extra_tokens"] + 20)) for row in rows]
    results.append(
        (
            "must-fail: a prediction from a padding 20 tokens longer fails the shift check",
            all(miss > 1 for miss in wrong),
        )
    )

    lines = [
        "| scenario | padding payload tokens | P (extra context tokens) | predicted shift "
        "(1 - r) * P | observed shift | constraint end | window start (B0 / padding) | "
        "gap with padding |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for row in rows:
        lines.append(
            f"| {row['scenario_id']} | {row['payload_tokens']} | {row['extra_tokens']} | "
            f"{row['predicted_shift']:.1f} | {row['observed_shift']} | "
            f"{row['b0']['constraint_end']} | {row['b0']['window_start']} / "
            f"{row['padding']['window_start']} | {row['gap_with_padding']} |"
        )
    (out / "shift.md").write_text("\n".join(lines) + "\n")
    (out / "results.json").write_text(
        json.dumps({"r": R, "rows": rows, "planted_inside": planted}, indent=2) + "\n"
    )
    for label, ok in results:
        print(f"{'PASS' if ok else 'FAIL'}  {label}")
    failed = sum(not ok for _, ok in results)
    print(f"{len(results) - failed} of {len(results)} conditions pass")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]), Path(sys.argv[2])))
