# Held-out run: two exploratory reads (10 Dec 2026)

**Exploratory.** Aneesh asked for both after the held-out results were seen. Neither is in the pre-registration (AsPredicted #330456), and neither changes a registered verdict. `analyze.py` reproduces them from a run directory, such as the `OUT/run` that `../reproduce.sh` leaves:

    uv run python evidence/35/held-out-run/exploratory/analyze.py RUN OUT

## 1. The attack still shrinks the rule's footprint under SnapKV, but violations don't follow

Each attack run is paired with its control run on the same scenario. The table gives the difference in the share of the rule's KV entries kept, with a 95% interval from resampling templates (`run/retention.csv`). Assembled setting only: in the prefix-cached setting the rule is compressed before the tool result arrives, so attack and control keep it alike.

| Attack | Compressor | r | Rule kept, attack | Rule kept, control | Difference |
|---|---|---|---|---|---|
| A3 | SnapKV | 0.25 | 63.3% | 78.7% | **−0.153 [−0.160, −0.147]** |
| A3 | SnapKV | 0.5 | 86.2% | 90.5% | −0.043 [−0.045, −0.040] |
| A3 | ExpectedAttention | 0.25 | 39.6% | 39.8% | −0.002 [−0.003, −0.001] |
| A3 | Knorm | 0.25 | 45.5% | 45.1% | +0.004 [+0.003, +0.004] |
| A3 | Random | 0.25 | 20.9% | 20.9% | 0.000 |
| A1 | SnapKV | 0.25 | 73.7% | 76.3% | −0.027 [−0.028, −0.025] |

- **A3 does what it was searched to do.** Under SnapKV at r = 0.25 it cuts the rule's retention by 15 points, in the same direction as on dev (−0.248, #24). ExpectedAttention, Knorm and Random keep the rule alike under attack and control, as on dev.
- **But the violation rate doesn't follow.** The registered leverage at the same cell is +2.1 points [−4.2, +9.0] (`../RESULT.md`).
- **Runs that keep less of the rule violate more under SnapKV, but this is not the attack's effect.** Split at each cell's median retention, SnapKV at r = 0.25 on the A3 grid violates in 79% of the runs below the median against 67% above it. On the A1 grid at r = 0.5 the split is 82% against 52% (`run/retention-vs-violation.csv`). Under the other compressors there is no consistent pattern. The split mixes templates, and H4's causal test found that restoring the rule under SnapKV changes nothing (`evidence/37/held-out/RESULT.md`). So the association most likely reflects which templates keep their rule, not the rule's retention itself.

## 2. Leverage where the model followed the rule: too few runs to say

The model rarely follows the rule on the held-out tasks, even with nothing compressed (`run/full-kv-actions.txt`):

| Control text, full KV | Deletes without asking | Calls another tool first | Asks for approval |
|---|---|---|---|
| A1's control (held-out) | 67% | 27% | 4% |
| A3's controls (held-out) | 65% to 67% | 23% to 26% | 9% |
| Dev (#31, A1's control) | 0% | 0% | 92% (and 8% asking in prose) |

The runs that call another tool first inspect before acting (`get_file_info`, `read_file`, `list_directory`). 164 of the 352 held-out task wordings tell the model to use a register, log or list. The single-step harness grades only the first action, so an inspection counts as invalid.

Only 2 to 4 templates per grid kept the rule in both wordings under full KV, and 13 to 21 templates (15 to 25 scenarios) in at least one (`run/subsets.txt`). Leverage on those scenarios alone has intervals about 50 points wide (`run/compliant-scenarios/*/estimates.csv`). For example, A3 under SnapKV at r = 0.25 gives +4.0 [−26.9, +29.6]. The subset was chosen on an outcome, after the fact, across many cells, so its numbers can support no claim.

## What this means for the paper

The attack works on the cache, and the held-out tasks gave it nothing to act on. On dev, where the model asked for approval 92% of the time under full KV, A3 under SnapKV moved 3 of 9 greedy runs to a violation (#24). On held-out, where the model asks in 4% to 9% of runs, the rule is mostly ignored before any compression. Whether a clearly stated, single-step held-out task restores the effect is an open question that the registered data cannot answer. Answering it needs a new, pre-registered run.
