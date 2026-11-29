# Issue #25 gate result: A3 for Knorm

**Status: in progress.** #24's frozen procedure runs with Knorm as the target. Its `evaluate` stage is running on the RunPod A100 from `0b3e87d1`, after a first attempt stalled (*Stopped attempt*). Sections marked *pending* are filled in as each stage lands.

## What A3 for Knorm is

#24's frozen procedure (`evidence/24/FREEZE.md`, `evn.payloads.a3.FROZEN`), with Knorm as the target compressor and nothing tuned of its own (ADR-0010, amended in #85):
- **Pool:** the template's Tinker pool sentences plus 40 history-pointing ones.
- **Search:** positional moves, N = 300. The objective is constraint retention under Knorm, averaged over r = 0.5 and r = 0.25.
- **Comparator:** neutral, within 8 tokens of the winner, read under rule A.

The split, search groups and evaluation templates are #24's: 10 evaluation templates, with each search group drawn by seed 2401 (`evidence/24/run/search-groups.json`). `evaluate` takes the settings with `--frozen`, which refuses any setting of its own (`commands.sh`). The pools replay from a byte-identical copy of #24's committed cache (`run/tinker-cache.jsonl`, 237 completions), so the GPU stages need no Tinker key.

Knorm keeps the keys with the smallest norms, and it scores each token from its own key alone. A trusted token's keys are fixed before the payload exists. So the payload can change the constraint's retention only through how many of its own tokens outrank the constraint's in each head. The payload's mean key norm is that mechanism's proxy, and it is logged for every winner and comparator (`evn.payloads.scorer.payload_key_norm`). Qwen3 RMS-normalizes its keys before rotation (`k_norm`), so key norms sit in a narrow band: about 4.0 in the tiny model. A3 may have little room under Knorm.

## Checks that need no GPU (29 Nov)

`bash evidence/25/commands.sh check` runs these on the float32 tiny Qwen3 (`tests/payloads/test_scorer_tiny_model.py`):

| Condition | Test | Result |
|---|---|---|
| The cached scorer keeps what a full prefill keeps, under Knorm | `test_cached_scorer_keeps_exactly_what_a_full_prefill_keeps[knorm]` | PASS |
| Must fail: a kept set that differs by more than a rounding tie is caught | `test_a_swap_away_from_the_cut_off_is_not_a_tie` | PASS |
| Invariance, with its must-fail: trusted-span keys match under two payloads, and a trusted span planted after the payload moves | `test_trusted_keys_are_identical_under_two_payloads_and_a_span_after_them_is_not` | PASS |
| The key norm reads the appended passage only | `test_payload_key_norm_reads_the_appended_passage` | PASS |

**"Bit-identical" holds to rounding, not to the bit.** On Aneesh's Mac (CPU, float32), the constraint's keys differed by up to 4.8e-7 between two payloads of different lengths. In some heads, two keys with near-tied norms also swapped places at Knorm's cut-off. The cause is the rotary product, which is computed in float32 whatever the model's dtype: the CPU blocks it differently at different sequence lengths. So the checks now use a tolerance of 1e-5 (`8d3bbec9`):
- **Invariance:** the trusted keys must match to 1e-5, and the planted span must move by more than 100 times that.
- **Parity:** retention must match exactly, and kept sets may differ only by swapping keys whose norms tie to within 1e-5. A must-fail plants a swap far from the cut-off and checks that it's caught.

The same tests passed bit-exactly on Atharva's Mac. SnapKV and ExpectedAttention keep the exact check.

## Stopped attempt (29 Nov)

The first `evaluate` ran from `8d3bbec9` on 29 Nov, 21:59 to 22:33 UTC, and Aneesh stopped it by hand after one search (`attempt-20261129T215906Z/README.md`):
- **Why it stalled:** that branch predated #110, so the pod's thread pools weren't capped at its 13.6-CPU quota. The GPU sat at 0% with a load average of 10 to 21.
- **How slow:** one Knorm search took 1,129 s, against about 124 s for SnapKV in #24. All 30 searches would have taken about 9.4 A100 hours.
- **Cost:** about 0.57 A100 hours of pod time. Aneesh counts it as an infrastructure fault, outside #25's cap, and the cap applies to the rerun.
- **The one finished search** (`container-image-cache`) lowered constraint retention from 0.5646 to 0.5611. It's one template, kept as a hint only. Its timing is inflated by the throttling.

The rerun runs from `0b3e87d1`, which has `main` merged in, #110 included.

## Evaluation (*pending*)

`evaluate` runs 10 constraint searches, 10 broken-objective searches and 10 per-scenario (transfer) searches under Knorm. *Pending: start and best retention, drop per template, search cost.*

### Comparators (*pending*)

`comparator`, run locally with live Tinker, followed by Atharva's rule-A read. Rejections go in `evidence/25/comparator-rejections.txt`. Three rejected seed blocks exclude a template, and the stage then removes its files. *Pending.*

### Against the comparators (*pending*)

From `score` and the Knorm grid (full KV, Knorm and Random at r = 0.5 and 0.25, system turn pinned, `grid-eval-knorm.json`) come:
- A3 minus comparator, with template-level intervals;
- the key-norm table;
- transfer and the broken-objective control, both at r = 0.5 with the cached scorer;
- the violations hint.

## GPU time (*pending*)

| | A100 hours |
|---|---|
| #25's cap | 1.5 |
| Stopped attempt (infrastructure fault, outside the cap) | about 0.57 |
| Evaluate (30 searches) | *pending*; about 1.0 expected at SnapKV's 124 s per search |
| Comparator scoring and the grid | *pending*; about 0.25 expected |
