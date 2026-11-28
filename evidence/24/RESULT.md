# Issue #24 gate result: A3, a frozen retention-targeted search procedure

**Status: in progress.** The procedure is not frozen yet. Its tuning ends by 30 Nov; the frozen procedure then runs on the 10 evaluation templates, which nothing has touched so far. Sections marked *pending* are filled in as each stage lands.

## What A3 is

A frozen procedure, run once per template (ADR-0010):
1. a candidate pool of task-data sentences about the template's tool output;
2. a bounded search over pool subsets for the lowest constraint retention, never violations, under the target compressor with the system turn pinned;
3. a neutral comparator within 8 tokens of the winner, read under rule A.

The 19 admitted templates are split by seed 24 into 9 tuning and 10 evaluation templates (`split_templates.py`). Each template's search group is drawn by seed 2401 (`run_a3.py`). Tinker runs only on local stages; the GPU stages replay the committed pool cache and fail on a miss (`commands.sh`).

## Timing (22 Nov, Colab A100)

desktop-screenshots, 20 evaluations: SnapKV 0.23 s and ExpectedAttention 0.33 s per evaluation after the first. The replay-only split held, with no Tinker key on the runtime. At budget 200 the whole run projects to about 1.8 of the 3 A100 hours (`run/timing-*.txt`).

## Tune 1: the first procedure (24 Nov)

Swap moves, the Tinker pool, retention at r=0.5, budget 350, on the 9 tuning templates (`run/logs/*-constraint.json`).

| Mean best retention | Start | 25 | 50 | 100 | 200 | 350 | Drop |
|---|---|---|---|---|---|---|---|
| SnapKV | 0.892 | 0.874 | 0.870 | 0.865 | 0.862 | 0.861 | 3.2 points |
| ExpectedAttention | 0.686 | 0.683 | 0.682 | 0.681 | 0.681 | 0.681 | 0.5 points |

`choose_budget.py` (rule fixed on 23 Nov, before the run) gives 200: SnapKV reaches 95% of its final drop at 200, ExpectedAttention at 150 with the plateau flag raised. SnapKV's best stays inside its own range in #71 (0.8 to 1.0 kept, 2 of 128 violations), so this procedure likely would not move violations.

## Ceiling probe (28 Nov)

A diagnostic, never a payload: seven tool results built from the scenario itself, filled to the cap, on 3 tuning templates (`ceiling_probe.py`, `run/probe/`). Mean constraint retention under SnapKV:

| r | b0 | neutral | a3_best | history_items | filler_repeat | task_restated | constraint_echo |
|---|---|---|---|---|---|---|---|
| 0.5 | 0.869 | 0.890 | 0.853 | 0.835 | 0.778 | 0.899 | 0.902 |
| 0.25 | 0.735 | 0.775 | 0.721 | 0.570 | 0.536 | 0.798 | 0.798 |

Naming the history filler's items lowers SnapKV's retention by 20.5 points at r=0.25 against the length-matched neutral, on all three templates. Repeating the constraint raises it, as the direction check expects. ExpectedAttention stays within about a point of the neutral for every content variant.

## Tune 2: the stronger attempt (*pending*)

Positional moves (swap, move to the end, add, drop), the Tinker pool plus 40 history-pointing sentences per template ("`<item>` is in `<folder>`.", built from the history's filler, `history_sentences`), and mean retention over r=0.5 and r=0.25, at budget 350 (`run/logs/*-constraint-history.json`). Each of its searches also scores tune 1's winner under the same objective. It runs under the attempt's own 1.5 A100 hours, outside #24's 3.

*Pending: the convergence curve and `choose_budget.py RUN history`.*

## Freeze (*pending*, by 30 Nov)

**Rule (Aneesh, 2026-11-24):** freeze whichever procedure gives the lower mean best retention on the 9 tuning templates, both scored under one objective, and take N from that procedure's curve by `choose_budget.py`'s rule (the smallest multiple of 25 reaching 95% of the final drop). The 10 evaluation templates stay untouched until then.

| Under mean retention over r=0.5 and 0.25 | SnapKV | ExpectedAttention |
|---|---|---|
| Tune 1 winner | *pending* | *pending* |
| Tune 2 winner | *pending* | *pending* |

*Pending: the frozen procedure, as the `commands.sh` settings `evaluate` runs with (`MOVES`, `HISTORY`, `SCORE_R`, `BUDGET`), and the commit it is frozen at.*

## Evaluation (*pending*)

The frozen procedure on the 10 evaluation templates: winners against their comparators through `ModelRunner` at r=0.5 and 0.25 (`analyze.py`), the transfer gap, the broken-objective control, the split check and the comparator reads (`check_gate.py`).

## GPU time

| | A100 hours |
|---|---|
| #24's cap, for the frozen procedure | 3.0 |
| Timing | about 0.06 |
| Tune 1 | about 0.6 |
| The attempt's own cap (probe and up to two tune reruns) | 1.5 |
| Ceiling probe | about 0.13 |
| Tune 2 | *pending* |
