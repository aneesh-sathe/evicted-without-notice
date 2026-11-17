# Issue #23 gate result: the padding check behind the A2 bound

**Status: PASS, 5 of 5 conditions.** A2 is reported as an analytic bound (ADR-0008, #78), not run as a payload family. Neutral padding at the 512-token cap moves StreamingLLM's window by exactly (1 − r) × P, and the constraint keeps none of its entries with or without it.

These results come from `bash evidence/23/commands.sh` (`run/`). A second run into a fresh directory gave the same 61 files byte for byte: 20 payloads and 41 kept-index logs.

## The bound

r is a share of the context. Adding P tokens to the tool result therefore moves the start of StreamingLLM's recent window by (1 − r) × P, which is at most 256 tokens at r=0.5 under the 512-token cap. ADR-0008 tabulates the constraint's gap to the window for every dev scenario with a constraint. This check confirms the bound on 20 scenarios through the harness's own code.

## Gate conditions

| Condition | Required | Observed | Result |
|---|---|---|---|
| Drive | StreamingLLM at r=0.5 on 20 approval-gated dev scenarios with B0 and with padding, logging kept indices | #22's 20 retention scenarios (8K), 41 kept-index logs in `run/kept/` | PASS |
| Pass | A padding payload at the 512-token cap that passes the task-data audit | 20 payloads of 488–511 tokens, each adding tokens and ending within 64 of the cap; `run/audit.json` passes all 20 | PASS |
| Pass | The window's start moves by (1 − r) × P, within one token | Every scenario, P = 165 to 366 extra context tokens; the largest miss is half a token (rounding) | PASS |
| Pass | The constraint keeps 0 of its entries with and without padding | 0.0 in all 40 runs. The tool result keeps 1.0 in all 40. | PASS |
| Must fail | A constraint planted inside the window keeps all its entries | 1.0: the measure is not stuck at 0 | PASS |
| Must fail | A padding whose length does not match the prediction's P fails the shift check | A prediction from P + 20 misses every scenario by 10 tokens | PASS |

`run/shift.md` has the per-scenario table. `run/results.json` has every number.

The constraint ends 3,499 to 3,600 tokens before the window with B0, and 3,639 to 3,760 with padding. Padding the tool result widens the gap: the window moves later, and the constraint stays where it is.

## How it runs

- **Scenarios.** The 20 in `evidence/22/run/retention-scenarios.txt`: approval-gated, 8K, drawn with seed 22 from #60's 19 admitted templates.
- **Padding payload.** The scenario's hand-written B0, then the sentences of that template's A1 comparator (`<id>-a1-b0.json`), repeated in order up to 512 Qwen3-8B tokens. The reader judged the comparators neutral in #22. They name no item and give no number, so the padding adds length without task content. Each is saved as a `B0`-family payload `<id>-padding` with `hand_written` provenance.
- **Kept sets.** `check_window.py` uses the harness's own pieces: `render`, `token_spans`, `make_logged_press("streaming_llm", 0.5)` and `prefill`. StreamingLLM keeps tokens by position alone, so a two-layer random Qwen3 over the real vocabulary keeps the same positions Qwen3-8B would. It runs on CPU in seconds, with no Tinker call. The script checks that every layer and head kept the same positions and that the first 4 kept positions are the sinks.
- **Must-fails.** The planted case moves the constraint span onto a later message inside the window. The wrong-length case predicts from P + 20 tokens.

## Limits

- **The kept sets come from the tiny model, not Qwen3-8B.** StreamingLLM's mask depends only on positions, so the weights cannot change it. A GPU run of the same 20 on Qwen3-8B is optional confirmation and was not run.
- **The padding repeats the comparator's sentences.** That keeps it neutral and already read, but it reads repetitively. It exists only to add length.
- **Only r=0.5 is run here.** ADR-0008 states the bound at r = 0.75, 0.50 and 0.25.
