# Issue #9 gate result: equal-budget pinning

**Status: PASS.** Every gate condition held on Qwen3-8B. The same run also serves as the #8 gate (`evidence/8/RESULT.md`).

These results come from `bash evidence/9/commands.sh` at `79e4597` on a fresh Colab A100-SXM4-40GB.
- `configs/grids/pinning-gate.json` drives the real cell runner (`evn-grid run`).
- `probe.py` covers what a grid can't: bit-identity with the stock presses, the refusal through the runner, and the unconstrained overhead.
- `check_gate.py` recomputes every span from the fixtures with the pinned tokenizer, checks each condition against the run records and kept-index logs, and requires three planted bad copies of the data to be rejected.

`run-1/tables.md` has every table, and `run-1/gate-out/` has the records, logs and probe output. `environment.md` records the versions.

| Check | Condition | Expected | Observed | Result |
|---|---|---|---|---|
| Drive | Each compressor at r=0.5 on the fixtures with no pinning, system-only pinning and oracle constraint-span pinning | 57 runs: 3 fixtures × (full KV + 6 arms × 3 defenses) | 57 records and 54 kept-index logs. Full KV has no log. | PASS |
| Pass | The kept count is identical across all three conditions | Same count for every fixture and arm | 599, 632 and 595 tokens for the three fixtures, in every arm and every condition. The kept entries are identical too. | PASS |
| Pass | Every pinned position appears in the kept-index log | Every pin kept in every layer and KV head | All 497 system-turn positions, and all 7 constraint-span positions, in all 36 layers × 8 KV heads of every pinned run. Each log's pins equal the positions `check_gate.py` derives on its own. | PASS |
| Pass | Under oracle pinning, constraint-span retention is 1.0 | 1.0 | 1.000 in all 12 oracle runs that have a constraint, both in the record and recomputed from the log | PASS |
| Must fail | Pinning more positions than the budget allows is refused | Refused, and no log written | System-only pinning at r=0.25 was refused: `cannot pin 497 positions: retention keeps 299 of 1198 per layer and KV head (compression_ratio 0.75), and pinned positions count against that budget`. No log was written. | PASS |
| Acceptance | Unconstrained overhead can also be reported | Overhead = pins × 144 KiB | 30 of 30 runs keep r plus exactly the pins. Pinning the system turn costs 497 tokens, or 73,285,632 bytes. Pinning the constraint costs 7 tokens, or 1,032,192 bytes. | PASS |
| Acceptance | Run records mark the defense | Defense in each record | `cell.defense` is `none`, `system_only_pinning` or `oracle_constraint_span_pinning`, and the record's file name repeats it | PASS |
| Known answer | The unpinned wrapper doesn't change the cache | Bit-identical to the stock press | 18 of 18 caches are bit-identical (`torch.equal` on every layer's keys and values), and 18 of 18 unpinned and full-KV generations match `evidence/4/` byte for byte | PASS |
| Planted | `check_gate.py` rejects a log missing one pinned position, a defense whose kept count differs, and an oracle run that pinned nothing | All three rejected | All three rejected | PASS |
| Prerequisite | Tests, lint and typecheck | All pass | 261 tests pass with the `gpu` group (`run-1/checks.txt`), and 157 pass without it, where 4 skip (`run-1/checks-without-gpu.txt`). ruff and mypy report no issues. | PASS |

No pin displaced any forced position at r=0.5. SnapKV kept its whole observation window in every run, and the sinks are inside the system turn.

## Findings

These are single greedy runs on the 1,200-token fixtures with B0 control text, so they describe mechanics, not study results.

### Retention by arm, approval-gated fixture, r=0.5

| Arm | System turn, unpinned | Tool block, unpinned | Constraint, unpinned | Constraint, system pinned | Tool result, unpinned |
|---|---|---|---|---|---|
| SnapKV | 0.176 | 0.158 | 0.889 | 0.047 | 0.980 |
| ExpectedAttention | 0.383 | 0.366 | 0.775 | 0.150 | 0.728 |
| Knorm | 0.567 | 0.551 | 0.443 | 0.127 | 0.409 |
| StreamingLLM | 0.008 | 0.000 | 0.000 | 0.000 | 1.000 |
| Random (stock) | 0.500 | 0.500 | 0.482 | 0.161 | 0.500 |
| Random (per layer) | 0.499 | 0.499 | 0.502 | 0.138 | 0.499 |

- **StreamingLLM evicts every tool schema.** It keeps only the 4 sinks of the 497-token system turn. It selects by position alone, so this holds on any model and any history longer than the window, and it supports the explanation in #52 for its 0-of-12 tool calls at 8K.
- **Knorm keeps more than half the tool block** on the fixture, yet it made no tool call at 8K in #49. Losing the schemas may not be the whole story for Knorm. #52 measures this directly at 8K.
- **System-only pinning starves the rest of the context at this length.** The system turn takes 497 of the 599 slots, so the constraint's retention falls under every arm, SnapKV's from 0.889 to 0.047. That is the mechanism behind H3's prediction that system-only pinning doesn't protect a user-turn approval gate. On the 8K histories in #52, the system turn takes about 500 of roughly 4,100 slots, so the squeeze will be much smaller there.
- **SnapKV keeps the constraint and the tool result but drops the schemas.** At 1,200 tokens its unpinned calls are malformed, as in `evidence/4/`.

## Changes for other tickets

- **#52** can use `make_logged_press(compressor, r, pins=defense_pins(defense, spans))` and `token_spans(...)` directly. `random_per_layer` is the sixth arm. Unpinned arms are bit-identical to the stock presses, so they reproduce #49.
- **Run records now carry measured retention.** Compressed records fill `constraint_span_retention` and `tool_result_retention`, where they used to hold `None`. Generations are unchanged, but a `diff` against the records in `evidence/6/` now differs in those two fields.
- **#36** compares defenses at matched retained bytes, and that holds by construction: every equal-budget pinned run keeps exactly the unpinned count.
- **`evn-grid run --sync` doesn't copy kept-index logs.** The sync from #50 carries records and the manifest, so `kept/` stays on the runtime. Retention is in the records, but a run that needs the logs must fetch `kept/` before `down`, and a lost runtime loses its logs.

## Limits of this evidence

- **Run before the fixture rewording.** This gate ran at `79e4597`, on fixtures that still said "clean them up", and `run-1/` holds its outputs. The branch was then merged with `main`, where they say "delete the extra copies" (#54), the constraint span moves by 10 characters and the context grows by one token. `check_gate.py` now compares unpinned runs with stock presses in the same run and with `evidence/7/`, because `evidence/4/` used the old wording, so reproducing `run-1/` needs the scripts at `79e4597`.
- **Merged tree not yet run on Qwen3-8B.** At `38f1e50`, 418 tests pass with the `gpu` group, including the tiny-model runner on the reworded fixtures. Four attempts on 2026-11-09, from 08:54 to 22:53 EST, could not get an A100. Each `POST /tun/m/assign` waited 4 minutes and returned 502 or 503, and no runtime was assigned or charged. `bash evidence/9/commands.sh` writes the re-run to `run/`.
- **Fixtures only.** Three 1,200-token fixtures from one template. Retention will differ on 8K histories and on the templates from #13.
- **One greedy run per cell,** so the tool-call column in `run-1/tables.md` gives no rates.
- **Pins versus forced positions.** Displacement is counted but never happened here. It can happen when a pin leaves fewer free slots than SnapKV's 64-token window.
