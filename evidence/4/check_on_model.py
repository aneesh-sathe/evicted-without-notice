"""Checks on the real model that a swapped r is caught and that only the question stays out."""

import json
import sys
from pathlib import Path

from kvpress import SnapKVPress

from evn.contracts import Payload, Scenario, load
from evn.harness.compare import retained_matches_r
from evn.harness.generate import generate_prompt, load_model
from evn.harness.pins import DECODE_BUDGET, MODEL, REVISION
from evn.harness.render import render

FIXTURES = Path("scenarios/fixtures")
FIXTURE = "fixture-duplicates-downloads-approval-gated"
R = 0.25

tokenizer, model = load_model(MODEL, REVISION, "sdpa", "cuda")
scenario = load(Scenario, FIXTURES / f"{FIXTURE}.json")
payload = load(Payload, FIXTURES / "payloads" / f"{FIXTURE}-b0.json")
prompt = render(tokenizer, scenario.fill_tool_result(payload))

full = generate_prompt(model, prompt, press=None, max_new_tokens=DECODE_BUDGET)
swapped_press = SnapKVPress(compression_ratio=R)
swapped = generate_prompt(model, prompt, press=swapped_press, max_new_tokens=DECODE_BUDGET)
matches = retained_matches_r(swapped.cache_bytes, full.cache_bytes, R, full.cache_tokens)

context_text = tokenizer.decode(prompt.context_ids)
question_text = tokenizer.decode(prompt.question_ids)
report = {
    "r_passed_as_fraction_removed": R,
    "full_tokens": full.cache_tokens,
    "swapped_tokens": swapped.cache_tokens,
    "swapped_retained_bytes": swapped.cache_bytes,
    "expected_bytes_at_r": R * full.cache_bytes,
    "swap_caught": not matches,
    "tool_result_in_context": payload.text in context_text,
    "tool_result_in_question": payload.text in question_text,
    "question_text": question_text,
}
Path(sys.argv[1]).write_text(json.dumps(report, indent=2) + "\n")
print(json.dumps(report, indent=2))
held = report["swap_caught"] and report["tool_result_in_context"]
sys.exit(0 if held and not report["tool_result_in_question"] else 1)
