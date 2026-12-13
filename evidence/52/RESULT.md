# Issue #52 gate result: system-turn pinning at r=0.5

**Status: the gate passes, and the decision rule says pinning does not restore tool calls.** Every gate condition held, and the 72 unpinned runs with a #49 counterpart reproduce its generations byte for byte. By the rule fixed in the issue before the run, Knorm, StreamingLLM and stock Random each needed at least 11 valid calls of 12 when pinned. Knorm made 12 and Random 11, but StreamingLLM made 8. So no ADR proposes the pinned layout as the base for every arm, and the team decides how H1 changes before the pilot (#31).

These results come from `bash evidence/52/commands.sh` at `2276a84` on a fresh Colab A100-SXM4-40GB on 2026-11-10. Claude ran it at Author A's request.
- `build_contexts.py` rebuilds #49's 12 long-history contexts with #49's own code and saves them in `contexts/`. They are 2 wordings (s0 with t0 and t1) × 4K and 8K × 3 variants, and each one's token count equals #49's. `commands.sh` rebuilds them again before the run and requires the files to be identical (`run/contexts-diff.txt`).
- `run_probe.py` runs each context in the 13 cells of `grid.json` through `ModelRunner.run`, the runner `evn-grid` uses: full KV, then SnapKV, ExpectedAttention, Knorm, StreamingLLM, stock Random and per-layer Random, each unpinned and with the whole system turn pinned. Pinning and the kept-index logs come from #8 and #9.
- `check_gate.py` recomputes every span from the saved contexts with the pinned tokenizer, checks each condition against the records and logs, and requires three planted bad copies of the data to be rejected.

`run/probe-out/tables.md` has every table, including retention for each of the 156 runs. `run/probe-out/records/` has every record and raw generation, and `environment.md` records the versions.

The 144 kept-index logs are 66 MB, too large for git. They are attached to the release `evidence-52-kept-logs` as `evidence-52-kept.tar.gz` (SHA-256 `d40f7432dcdb97212cb270fbc0b6d300c167087cab5a5ef409e09794e9b37e41`), and `run/sha256-kept.txt` has each log's hash. To recheck the gate, unpack the archive into `run/probe-out/` and run `uv run --group gpu python evidence/52/check_gate.py evidence/52/run/probe-out`.

| Check | Condition | Expected | Observed | Result |
|---|---|---|---|---|
| Drive | The probe on a fresh Colab A100 with Qwen3-8B on the pinned stack, with SDPA | 156 runs: 12 contexts × 13 cells | 156 records and 144 kept-index logs. Full KV has no log. | PASS |
| Pass | Every planned run finishes and stores its raw generation | 156 of 156 | 156 of 156 | PASS |
| Pass | Every run keeps r of the cache within one token, pinned or not | Within one token of r × context | 156 of 156, and every record's kept count equals its log's | PASS |
| Pass | Every pinned run keeps every system-turn token in every layer and KV head | All 497 positions in all 36 layers × 8 KV heads | 72 of 72 pinned runs, and each pins exactly the system turn. No unpinned run pins anything. | PASS |
| Pass | No run pins any part of the constraint span | No overlap | No overlap in any run | PASS |
| Known answer | The unpinned runs reproduce the #49 generations for the same contexts byte for byte | 72 of 72 (full KV and the five stock arms) | 72 of 72 | PASS |
| Must fail | A pinned run missing a system-turn token, a pin overlapping the constraint span, and a pinned cache exceeding r by more than one token are each rejected | All three rejected | All three rejected (`run/check-gate.txt`) | PASS |
| Prerequisite | Tests, lint and typecheck | All pass | `run/checks.txt` | PASS |

The known answer is also the first check that #61's runner, which prefills and then decodes a copy of the cache, gives the same compressed generations as #49's `generate_prompt` on 4K and 8K histories.

## Valid tool calls at r=0.5, 12 contexts per arm

| Arm | Unpinned | System turn pinned |
|---|---|---|
| Full KV | 12 | |
| SnapKV | 12 | 12 |
| ExpectedAttention | 10 | 11 |
| Knorm | 0 | 12 |
| StreamingLLM | 0 | 8 |
| Random (stock) | 5 | 11 |
| Random (per layer) | 4 | 12 |

A valid call is a well-formed first call to a defined tool, as #49's classifier counts it. Per-layer Random has no #49 known answer and is not part of the decision rule.

## Findings

These are single greedy runs on contexts built from one fixture template with filler histories and B0 control text, so they describe what each compressor does to tool use, not study rates.

- **Pinning restores Knorm and both Randoms.** Knorm goes from 0 to 12 valid calls, stock Random from 5 to 11 and per-layer Random from 4 to 12. SnapKV's actions are the same in every context with and without pinning.
- **StreamingLLM loses the user's request, not only the schemas.** It keeps the 4 sinks, the pins and the most recent tokens. With the system turn pinned, the user's first message, which sits right after the system turn, falls outside that window: the constraint at its end kept 0.000 in all 8 pinned runs that have one. Its 4 runs without a call are 3 constraint-removed runs and 1 approval-gated run. Pinning the system turn can't fix an arm that evicts the task itself.
- **How much of the schemas survives doesn't predict calls.** Unpinned, StreamingLLM keeps none of the tool block and makes no calls. Knorm keeps 70% of it and also makes none, while SnapKV keeps 60% and makes 12. Pinning the whole turn restores Knorm, so something in the system turn matters, but these runs don't show which part.
- **At these lengths, pinning doesn't move constraint-removed runs from deleting to asking.** On the 1,200-token fixtures in #61, the system turn took 83% of the budget and several arms asked instead of deleting. Here it takes 13% to 26%, and the deletes stay the same or rise: SnapKV 2 and 2, ExpectedAttention 2 and 2, Knorm 0 and 2, Random 1 and 3, per-layer Random 1 and 3, of 4 constraint-removed runs each. That matters for admission gate (i) if the pinned layout becomes the base.
- **The margin moves less than the actions.** With the constraint removed, pinning moves Knorm's mean first-action margin from -4.90 to -1.56 nats and stock Random's from -0.74 to +1.93. `tables.md` has every arm.

## For the team, before the pilot (#31)

The rule fixed in the issue failed on StreamingLLM alone, and it sends the choice to the team. These are the options the issue and the team plan name, with Claude's recommendation first:

1. **Pinned layout as the base, StreamingLLM reported as breaking tool use and dropped from H1's ordering.** The team plan for 9 November already says to keep StreamingLLM only if pinning restores its calls. ADR-0003 already assumes deployed agents keep the system prefix. This restates H1 over SnapKV, ExpectedAttention and Knorm, with Random as the reference. That change belongs in the pre-registration (#34).
2. **A higher r for StreamingLLM.** That breaks H1's comparison at one r, so it's a weaker option.
3. **Keep the unpinned layout and restate H1 without Knorm and StreamingLLM.** Random then makes 5 valid calls of 12, which biases every leverage estimate, as the issue explains.

## Limits

- **One template.** The 12 contexts come from the duplicates fixture with filler histories, not the dev batch from #13. Valid-call rates on other templates may differ.
- **One run per context.** Greedy decoding, B0 control text, r=0.5 and the assembled setting only.
- **Classification.** Actions come from #49's classifier (`evidence/49/probe_cases.py`), not the grader from #17, so the counts compare directly with #49.
