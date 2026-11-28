# Issue #11 gate result: equal-budget restoration

**Status: PENDING.** The A100 run has not happened yet. On 2026-11-28, `colab new` for `evn-colab up` failed with `ConnectionError: ('Connection aborted.', RemoteDisconnected(...))`. `up` then hung for 65 minutes without exiting until it was killed. Nothing was assigned or charged. The step logs are in `failed-assign/attempt-1/`.

Only a local stand-in has run so far (below), so every gate condition stays unverified until the A100 run.

## How to run it

From a clean checkout of this branch, signed in to the Colab CLI:

```bash
bash evidence/11/commands.sh evidence/11/run
```

The probe needs a few minutes once Qwen3-8B is loaded, so the whole run is about 15 minutes of A100 time (under 2 compute units). The script runs the local checks, starts a runtime, runs `probe.py`, fetches `gate-out/` (`results.json`, `tables.md`, GPU and package versions) and stops the runtime. It exits 0 only when every check in the probe passes.

## What it runs

`probe.py` covers the two fixtures that have a constraint (approval-gated and approved-action), each with its three payloads: the hand-written B0, A4, and A4's matched B0. For each of those six contexts it:

1. Prefills full KV, and separately SnapKV at r=0.5 with the system turn pinned (ADR-0009).
2. Restores the constraint span from the full prefill (targeted restoration).
3. Restores as many random positions from the full prefill (random restoration). The positions are drawn outside the system turn and the constraint, with seed `11 + index`, and the seed is recorded.
4. Separately compresses with the system turn and the constraint pinned at equal budget, as the known answer.
5. Decodes greedily from the full, compressed, targeted and random caches.

| Check | Condition |
|---|---|
| Pass: bitwise | Every entry of the compressed, targeted and random caches is bit-identical to the full prefill's entry at the same position, compared by bytes (`entries_match`). |
| Pass: kept counts | The compressed, targeted, random and pinned caches hold the same number of positions. |
| Pass: span retention | Under targeted restoration, constraint-span retention is 1.0. Before restoration, and under random restoration, it is reported. |
| Pass: random | Every drawn position is kept after random restoration, and the system-turn pins survive both restorations. |
| Must fail | Restoring the approval-gated cache from the approved-action fixture's full cache is refused, because the context's SHA-256 differs. |
| Known answer | Targeted restoration keeps exactly the positions that equal-budget pinning of the system turn plus the constraint keeps (`targeted_equals_pinning`, reported per context). |

## Stand-in run (2026-11-28, local CPU)

The probe was run with a tiny random Qwen3 (36 layers, 8 KV heads, float32) in place of Qwen3-8B, on the real tokenizer and fixtures. Every check passed. Constraint retention was 0.108 to 0.203 after compression, and 1.000 after targeted restoration in all six contexts. Targeted restoration equalled equal-budget pinning in all six. The refusal read: `the full cache comes from another context (sha256 d6160bbcde04, compressed e2860bffd00c), so it is a different scenario`.

The stand-in skipped Qwen3-8B, bf16, the A100 with SDPA, and real generations. On the stand-in the full and compressed prefills are bit-identical. On the A100 that rests on SDPA returning the same bytes for the same inputs in two separate prefills, which `evidence/49/` found across runtimes.

## Notes for #37

- **Restoration equals equal-budget pinning.** kvpress compresses each layer after its attention has run over the whole context. So the entries a compressed prefill keeps are already the full prefill's, and restoring span S while evicting the lowest-scored unprotected entries keeps the same cache as pinning S at equal budget. The exception is when the swap reaches tied scores, such as SnapKV's 64-token window. `restore` still copies from a separate full prefill so the bitwise check and the scenario refusal are real. #37 could run targeted restoration as a pinned cell instead, at one prefill per run.
- **Random restoration can lower constraint retention.** The entries it evicts to make room can be constraint entries (0.108 to 0.086 in the first stand-in context). H4's contrast includes that.
- **Random positions can already be kept.** Some drawn positions are already kept in some heads, so random restoration can swap fewer entries than targeted restoration. `entries_evicted` records both counts. #37 may want to draw only from positions the compressor evicted.
- **Same positions as targeted.** #37's must-fail refuses random restoration that picks the targeted positions. Here random positions are drawn outside the constraint, so they can't coincide.
