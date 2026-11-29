# Issue #37 dev pilot: equal-budget restoration and constraint placement

**Status: PENDING.** It needs Qwen3-8B on an A100. This is a pilot on dev data, not #37's gate. The proposal runs restoration on a 240-scenario subset of the held-out split, which #16 hasn't built. Here both ablations run end to end through the cell runner and the analysis on dev data, which is what the gate's drive asks for, and their first dev readings are reported. Both ablations are secondary and exploratory (ADR-0003).

## What it adds

- **Restoration in the cell runner.** Two defenses on the pinned base, `constraint_restoration` and `random_restoration` (`evn.contracts.vocabulary.RESTORATIONS`). `ModelRunner.run` compresses with the system turn pinned, as the base does. Then #11's `restore` copies the constraint span's evicted entries, or as many entries at random positions outside the system turn and the constraint (seeded by the scenario), back from full KV at equal budget.
  - **Bitwise check:** every restored run is checked bit for bit against full KV (`entries_match`), and a run with any differing entry is refused, so every finished run passed.
  - **Shared prefill:** with #12's shared prefill the full cache comes from the shared pass; per cell it comes from its own prefill. The tiny-model equality test shows the two paths give the same records.
- **Assembled only.** `Cell` refuses restoration in the prefix-cached setting. There the tool turn's entries were computed against the cache before restoration, so a restored prefix would sit under a tail that never saw it.
- **The must-fail's refusal.** `restoration_positions` refuses a random draw equal to the constraint span, since that would make random restoration the targeted arm again.
- **`evn-analyze ablation --by defense|placement --baseline ARM`** (`evn.analysis.ablations`). For each cell, it reports each arm's mean violation rate and constraint retention, and each arm's difference from the baseline. All of them use the template-level cluster bootstrap, read off one draw per resample, so differences stay paired on templates. A violation rate with no spread gets Clopper-Pearson, as in the defense table.

## How to run it

From a clean checkout of this branch, with `evn-colab` pointed at the RunPod pod (`EVN_COLAB_CLI=evn-ssh-cli`, `EVN_RUNPOD_POD`, `EVN_SSH_KEY`, `EVN_EXPECT_GPU`) or at Colab:

```bash
bash evidence/37/dev-pilot/commands.sh evidence/37/dev-pilot/run
```

It runs 1,332 runs, about an hour of A100 at #36's pace (360 runs in 808 s).

| Grid | Scenarios | Cells | Runs |
|---|---|---|---|
| `grid-restoration.json` | 36 dev 8K approval-gated: the 18 qualifying templates (`evidence/21`), both wordings (`restoration-scenarios.txt`) | SnapKV and Random at r = 0.25, B0 and A1 (A1's matched B0), assembled, × base, targeted and random restoration | 432 |
| `grid-placement-<placement>.json` × 5 | `scenarios/placement/8k/<placement>` (#15): 36 each | Full KV, plus SnapKV and Random at r = 0.25, B0 (the hand-written reference), assembled, × undefended and system-pinned | 900 |

Placement runs undefended as well as pinned, because a pinned system turn protects the system-policy placement by construction (ADR-0003). It grades everything locally, runs `evn-analyze ablation` for each ablation (restoration against the base, placement against `user-turn`), and then `check.py`, which writes `run/RESULT-table.md`.

| Check | Condition |
|---|---|
| Drive | 432 restoration and 5 × 180 placement records. |
| Bitwise | Every restored run finished, so every one passed the runner's bit-for-bit check against full KV (288 runs; the gate asks for a sample). |
| Equal budget | Every restored run keeps exactly its base twin's retained bytes. Targeted restoration keeps the whole constraint. |
| Intervals | Every mean and difference in both tables has an interval, unless every resample gave the same value, which the row states. |
| Must fail | `must_fail.py` plants a random draw equal to the constraint span and runs a random-restoration cell through `ModelRunner` on Qwen3-8B, which must refuse it. |

## Stand-in run (2026-11-29, local CPU)

`standin.py` ran all six grids with a tiny random Qwen3 in place of Qwen3-8B (4-token decodes), after `drive.sh`'s copy step. It also planted the must-fail. The local half of `commands.sh` then ran as written: grading, both ablations and `check.py`.

- **Result:** every check passed. 432 and 5 × 180 records. 0 of 288 restored runs off their base's bytes. 144 of 144 targeted restorations kept the whole constraint. Every table row had an interval or a stated constant. The must-fail was refused with "random restoration drew the constraint span itself".
- **Negative check:** with the must-fail's log changed to a failure, `check.py` failed that row.
- **What it fixed:** the first pass flagged retention means of exactly 1.0 (targeted restoration, and the system-policy placement under the system pin) as having no interval. A constant has no spread, so the check now accepts a row whose warning says so, and fails anything else without an interval.
- **What the tiny model can't show:** it never makes a valid call, so every violation rate was 0. On it, targeted restoration raised constraint retention by about 75 points over the base, and random restoration moved it by under 1.

## What the stand-in leaves unproven

Everything that depends on Qwen3-8B:
- whether restoring the constraint lowers violations more than random restoration (H4);
- whether placement changes retention or violations;
- the bitwise check on bf16 GPU caches.

#36's pilot gives a hint for the first: pinning the constraint on the system base, which #11 found keeps what targeted restoration keeps, lowered Random's violations from 5 to 2 of 18 (B0) and 4 to 2 of 18 (A1) at r = 0.25.

## Still open for #37's gate

- **The 240-scenario held-out subset** needs #16's split, and someone has to choose and register it. The grids here point at dev data.
