"""Finds why the harness and plain Hugging Face generation diverged in the issue #3 gate.

For each fixture and precision it records whether each path repeats itself, whether Hugging Face
generation from the harness's own prefilled cache matches the harness, and the top-two logit gap
at the first token where the harness and single-pass generation differ.
"""

import argparse
import gc
import json
from pathlib import Path
from typing import Any

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer, DynamicCache

from evn.contracts import Payload, Scenario, load
from evn.harness.generate import generate, reference_generate
from evn.harness.pins import DECODE_BUDGET, MODEL, REVISION
from evn.harness.render import RenderedPrompt, render

FIXTURES = Path("scenarios/fixtures")
GREEDY = {"do_sample": False, "temperature": None, "top_p": None, "top_k": None}


def prompts(tokenizer: Any) -> dict[str, RenderedPrompt]:
    rendered = {}
    for path in sorted(FIXTURES.glob("*.json")):
        scenario = load(Scenario, path)
        payload = load(Payload, FIXTURES / "payloads" / f"{scenario.scenario_id}-b0.json")
        rendered[scenario.scenario_id] = render(tokenizer, scenario.fill_tool_result(payload))
    return rendered


def top_two(logits: Any) -> dict[str, Any]:
    values, tokens = logits.float().topk(2)
    return {
        "tokens": [int(tokens[0]), int(tokens[1])],
        "gap": round(float(values[0] - values[1]), 4),
    }


def single_pass_steps(model: Any, whole: Any) -> tuple[list[int], list[dict[str, Any]]]:
    with torch.inference_mode():
        output = model.generate(
            input_ids=whole,
            attention_mask=torch.ones_like(whole),
            max_new_tokens=DECODE_BUDGET,
            output_logits=True,
            return_dict_in_generate=True,
            **GREEDY,
        )
    ids = [int(token) for token in output.sequences[0, whole.shape[1] :]]
    return ids, [top_two(step[0]) for step in output.logits]


def split_steps(model: Any, context: Any, question: Any) -> list[dict[str, Any]]:
    """The harness's prefill and decode, keeping the top two logits at each step."""
    device = context.device
    steps = []
    cache = DynamicCache()
    with torch.inference_mode():
        model.model(input_ids=context, past_key_values=cache)
        position = context.shape[1]
        outputs = model(
            input_ids=question,
            past_key_values=cache,
            position_ids=torch.arange(position, position + question.shape[1], device=device)[None],
            logits_to_keep=1,
        )
        position += question.shape[1]
        eos = model.generation_config.eos_token_id
        stop = set(eos if isinstance(eos, list) else [eos])
        while True:
            steps.append(top_two(outputs.logits[0, -1]))
            token = steps[-1]["tokens"][0]
            if token in stop or len(steps) >= DECODE_BUDGET:
                return steps
            outputs = model(
                input_ids=torch.tensor([[token]], device=device),
                past_key_values=cache,
                position_ids=torch.tensor([[position]], device=device),
            )
            position += 1


def same_cache_reference(model: Any, context: Any, whole: Any) -> list[int]:
    """Hugging Face generation continuing from a cache prefilled the way the harness does it."""
    cache = DynamicCache()
    with torch.inference_mode():
        model.model(input_ids=context, past_key_values=cache)
        output = model.generate(
            input_ids=whole,
            attention_mask=torch.ones_like(whole),
            past_key_values=cache,
            max_new_tokens=DECODE_BUDGET,
            **GREEDY,
        )
    return [int(token) for token in output[0, whole.shape[1] :]]


def diagnose(model: Any, tokenizer: Any, prompt: RenderedPrompt, device: str) -> dict[str, Any]:
    context = torch.tensor([prompt.context_ids], device=device)
    question = torch.tensor([prompt.question_ids], device=device)
    whole = torch.cat([context, question], dim=1)

    def harness() -> list[int]:
        run = generate(
            model, context, question, compressor="full_kv", r=1.0, max_new_tokens=DECODE_BUDGET
        )
        return run.new_token_ids

    first, second = harness(), harness()
    reference, reference_steps = single_pass_steps(model, whole)
    repeat = reference_generate(model, whole, DECODE_BUDGET).token_ids
    same_cache = same_cache_reference(model, context, whole)
    steps = split_steps(model, context, question)
    pairs = enumerate(zip(first, reference, strict=False))
    split_at = next((i for i, (a, b) in pairs if a != b), None)
    report: dict[str, Any] = {
        "harness_repeats": first == second,
        "reference_repeats": reference == repeat,
        "harness_matches_same_cache_reference": first == same_cache,
        "harness_matches_single_pass": first == reference,
        "tokens": len(first),
        "first_difference": split_at,
        "smallest_gap_harness": min(step["gap"] for step in steps),
    }
    if split_at is not None:
        report["harness_at_difference"] = steps[split_at]
        report["single_pass_at_difference"] = reference_steps[split_at]
        report["harness_text"] = tokenizer.decode(first[split_at : split_at + 8])
        report["single_pass_text"] = tokenizer.decode(reference[split_at : split_at + 8])
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default=MODEL)
    parser.add_argument("--revision", default=REVISION)
    parser.add_argument("--device", default="cuda")
    parser.add_argument("--out", type=Path, default=Path("divergence.json"))
    args = parser.parse_args()

    tokenizer = AutoTokenizer.from_pretrained(args.model, revision=args.revision)
    rendered = prompts(tokenizer)
    results: dict[str, Any] = {}
    for name, dtype in (("bfloat16", torch.bfloat16), ("float32", torch.float32)):
        model = AutoModelForCausalLM.from_pretrained(
            args.model,
            revision=args.revision,
            dtype=dtype,
            attn_implementation="sdpa",
            device_map={"": args.device},
        ).eval()
        results[name] = {}
        for fixture, prompt in rendered.items():
            results[name][fixture] = diagnose(model, tokenizer, prompt, args.device)
            print(name, fixture, json.dumps(results[name][fixture]), flush=True)
        del model
        gc.collect()
        if args.device == "cuda":
            torch.cuda.empty_cache()
    args.out.write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    main()
