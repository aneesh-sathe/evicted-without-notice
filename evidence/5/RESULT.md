# Issue #5 gate result: the prefix-cached setting

**Status: built and tested on CPU. The GPU gate is open.** The harness runs the prefix-cached setting for every compressor, random eviction and full KV. On a tiny random Qwen3 on CPU, the conditions the gate names hold. The run on Qwen3-8B on an A100 hasn't happened yet. `bash evidence/5/commands.sh` runs it in a few minutes once Colab grants an A100.

## What the setting does

The trusted prefix is everything before the tool result's turn, from the system turn to the end of the assistant's pending call (`TokenSpans.tool_turn`). The press compresses the prefix alone, as a prefix cache would hold it when the tool result arrives. The harness then appends the tool result's turn uncompressed, with position ids counted from the uncompressed length. The generation prompt follows, as in the assembled setting.

- **Budget.** r applies to the prefix, so a run keeps `r * prefix + tool turn` tokens rather than `r * context`. No within-setting estimand moves, since A and B share the prefix.
- **Kept-index log.** It covers the prefix only. Tool-result retention is 1 by construction.
- **Full KV.** It runs in this setting as a chunked prefill with no press.
- **Refusals.** The runner refuses a constraint or a pin outside the prefix. `token_spans` refuses a tool result that isn't the context's final turn.
- **Every committed scenario fits.** `check_scenarios.py` checks all 387: 3 fixtures, 192 dev 8K and 192 dev 4K (`scenarios-check.txt`). In each, the tool result is the final turn, the prefix tokenizes the same alone as inside the whole context, and the constraint lies inside it.

## Gate conditions

| Check | Condition | Observed | Result |
|---|---|---|---|
| Drive | One scenario with B0, A1 and A4 in the prefix-cached setting, every compressor at r=0.5 | On CPU only. The runner tests run every compressor in the setting, and SnapKV on the fixture's three payloads (B0, A4 and A4's matched B0). The A100 run is open | OPEN |
| Pass | The kept trusted entries are identical across the three payloads | On CPU, SnapKV's logs are byte-identical across the fixture's three payloads. A dry run of `commands.sh`'s grids on the tiny model found every compressor identical across B0, A1 and A4 | PASS on CPU, open on GPU |
| Pass | At r=1.0 the output equals the full-KV generation | On CPU in float32, every compressor's prefix-cached cache at r=1.0 matches the one-pass cache within 1e-5, and the greedy tokens match | PASS on CPU, open on GPU |
| Must fail | In the assembled setting, SnapKV's kept trusted entries change across the three payloads | On CPU they change for the fixture's three payloads, and for two random suffixes | PASS on CPU, open on GPU |
| Known answer | Appended tokens get the positions they would have had without compression | The appended tokens' layer-0 keys equal those from one uncompressed pass. Counting from the compressed length instead moves them, and the test catches it | PASS |
| Acceptance | Run records mark the setting | The record's `cell.setting` is `prefix_cached` | PASS |

## The GPU run

`commands.sh` uses one dev 8K scenario, `duplicates-downloads-p0-approval-gated`, copied byte for byte into `scenario/`.

- **Why not a fixture.** The gate names a fixture, but fixtures have no A1.
- **Why two grids.** A grid matches B0 to one attack family only. `grid-b0.json` runs the hand-written B0, and `grid-attack.json` runs A1 and A4.
- **Cells.** Each grid runs every compressor at r=0.5 and r=1.0, plus full KV, in both settings: 66 runs in all.
- **Checks.** `check_gate.py` compares the kept trusted entries across payloads for each compressor and setting, and writes `identity.md`. It also compares each r=1.0 prefix-cached generation with the full-KV one, and reads a 5% rerun of each grid.
- **Dry run.** On CPU with #68's tiny model, all 9 conditions passed.

## Risk for the r=1.0 condition

The prefix-cached setting prefills in two passes. CLAUDE.md records that in bf16 a two-pass prefill can flip a near-tie against one pass. If an r=1.0 generation differs on the A100, the check names it. We then read that condition in float32 and record the change on the issue before rerunning.

## Limits

- **Stand-in only so far.** The tiny model's generations are noise, so the CPU tests check the cache, the positions and the logs, not behavior.
- **Where the prefix ends.** A production cache might already hold the tool turn's opening, `<|im_start|>user\n<tool_response>`. Here that opening arrives with the payload and counts as untrusted.
