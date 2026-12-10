# A3's frozen procedure (#24)

Author A decided on 2026-11-28, before any evaluation-template search, to freeze the stronger A3 that the time-boxed attempt built (ADR-0010; the attempt and its own 1.5 A100-hour cap were his 2026-11-27 decisions).

- **Pool:** each template's 40 neutral pool sentences plus 40 history-pointing ones, `"<item> is in <folder>."` for items of the history's filler listings, built from the history with no generator call and checked like the rest of the pool (`evn.payloads.pool.history_sentences`).
- **Search:** positional moves (swap, move to the end, add, drop; `evn.payloads.search`), budget **N = 300**.
- **Objective:** constraint retention averaged over r = 0.5 and r = 0.25, so one payload serves both confirmatory cells (ADR-0012).
- **Budget rule** (fixed before the tune, `evidence/24/choose_budget.py`): the smallest multiple of 25 at which every compressor reaches 95% of its 350-evaluation drop. SnapKV reached it at 250, ExpectedAttention at 300.

**Why this procedure.** On the 9 tuning templates, under the same averaged objective, its mean best constraint retention is 0.597 under SnapKV against 0.794 for the first procedure, and 0.533 against 0.536 under ExpectedAttention. The rule fixed on 2026-11-27 freezes whichever is lower. Under ExpectedAttention the drop stays under 1 point of retention, so its A3 is expected to be close to a null.

**Evidence.** The tune ran on a RunPod A100-SXM4-80GB (ADR-0006 amendment), driver 595.112.07, from `dbaaa658` plus `main`'s RunPod backend, with outputs at `d064228e` on `issue-24-a3-runpod`: `evidence/24/run/logs/*-constraint-history.json`, `evidence/24/run/colab/20261128T211644Z/`. The ceiling probe that motivated it is `evidence/24/run/probe/` (`f65fdca1`).

**Run evaluate with** `BUDGET=300 bash evidence/24/colab.sh evaluate`. The `evaluate` stage passes the frozen flags itself.
