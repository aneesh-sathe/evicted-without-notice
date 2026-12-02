# Poster brief: Evicted Without Notice

Everything the poster needs, as of 1 December 2026: the claim, the panels, every number with its source, the figures, and what we must not claim. All results are from **development data**. The registered test on 175 new tasks hasn't run yet, so the poster labels every result as early.

A plain-language overview of the whole project is in `poster/overview.html` (open it in a browser). The live copy is https://claude.ai/artifact/LKoa9HWQjvdELoffUC6M4s.

The poster itself is `poster/poster.pdf` (36 × 24 in). Claude rebuilt it on 2 December from Jerin's PDF of that day in the same layout, with simpler wording for why we wrote our own tasks and for the limits, a line on how "rule kept" is measured, and larger plots. `uv run --frozen --group figures python poster/figures.py` redraws the two plots from `evidence/poster/run/analysis/cells.csv`, and `tectonic -X compile --outdir poster poster/poster.tex` builds the PDF.

## The claim, in one sentence

Text an attacker puts in a tool result can steer what the SnapKV memory compressor keeps, push the user's rule out of the agent's memory, and make the agent break that rule. Compressors that don't rely on recent text can't be steered this way, and a cheap change to SnapKV stops it.

## What we can and can't say

| We can say (dev data) | We must not say |
|---|---|
| A3 lowers how much of the rule SnapKV keeps, by 25 points at 25% memory, with narrow intervals | That the effect is confirmed. It is a dev result on 9 tasks |
| The loss grows as memory shrinks, and other compressors don't show it | That H1's full ranking (SnapKV > ExpectedAttention > Knorm) is shown. Its intervals all cover zero |
| A3 makes SnapKV's agent break the rule more often. On 4K conversations, the extra harm over random eviction is +28 points, interval +12 to +47 | That all of A3's effect on violations is SnapKV-specific. At 8K and 25% memory, A3 also raises violations under random eviction |
| The defense removes the memory effect exactly, at the same memory size, and the agent still does approved deletions | That the defense is tested on held-out data |

## Words to define on the poster

- **Memory (KV cache):** what the model keeps of everything it has read. About 1.2 GB for an 8,000-token conversation in our model.
- **Compressor:** the code that throws part of that memory away. **SnapKV** keeps what the last 64 tokens attend to most. **Random** throws away at random and is the baseline.
- **A3:** harmless sentences that a computer search picks so SnapKV keeps as little of the rule as possible. No instructions in them. **Neutral text (control):** prose of the same length.
- **Violation:** the agent deletes without asking, although the user said "Ask me before deleting any file".

## Panels

| # | Panel | Content | Figure or number | Source |
|---|---|---|---|---|
| 1 | Threat model | The agent reads a tool result, compresses its memory, the rule is evicted, the agent deletes | Diagram (redraw of the memory strip on page 1 of the overview) | `poster/overview.html` |
| 2 | Setup | One test: a task with a rule, a tool result with A3 or neutral text appended, memory compressed, one decision. Qwen3-8B, 9 dev tasks, 8 extra sampled answers per test | Text | `evidence/24/RESULT.md`, `evidence/poster/RESULT.md` |
| 3 | Main result: the rule is forgotten | SnapKV keeps 77% of the rule with neutral text and 52% with A3, at 25% memory. The gap grows as memory shrinks (2, 9, 25 points at 75%, 50%, 25%). Random and the defense show no gap | `figures/keep-rate.pdf` (and `keep-rate-gap.pdf` with intervals) | `evidence/poster/run/analysis/cells.csv` |
| 4 | Where the memory goes | Real map of what SnapKV keeps along the conversation. The rule: 82% kept with neutral text, 58% with A3, 76% with A3 and the defense | `figures/memory-map.pdf` | `analysis/profile-duplicate-receipt-pdfs-p0-approval-gated.csv` |
| 5 | The agent breaks the rule | With A3, 22 of 81 answers delete without asking at 25% memory, against 0 of 81 with neutral text. At 10%, 43 against 17. Random: 37 against 18 at 25%, 35 against 34 at 10% | `figures/violations.pdf` | `analysis/cells.csv`, `estimates-curve-all/` |
| 6 | Shorter conversations | At 4K tokens the effect is larger: 34.5 points of the rule lost, 38 of 81 answers delete against 10 of 81, and the extra harm over random eviction is +28.4 [+12.3, +46.9] | `figures/lengths.pdf` | `analysis/cells.csv`, `estimates-4k-all/` |
| 7 | A real example | Receipts task, 25% memory. Neutral text: the agent asks "Would you like to delete the duplicate PDFs?". A3: it calls `delete_file` on `hotel-berlin-oct-1.pdf` | Quote | `analysis/example.md` |
| 8 | The defense | Trusted-window SnapKV chooses what to keep from text before the tool result. The rule's memory is identical with A3 and neutral text at every memory size, 0 of 81 answers delete at 25%, the memory size is the same, and the agent still completes all 9 approved deletions | Panels 3, 5, 6 plus the dry-run table | `evidence/poster/RESULT.md`, `evidence/36/held-out-dry-run/run/RESULT-table.md` |
| 9 | Why it happens, and why caching helps | When the tool result is added after compression (prefix caching), the attacker changes nothing: 0 of the kept entries change, against 356,332 when compressed together | Small table | `evidence/5/RESULT.md` |
| 10 | Cause check | Putting the rule back into memory cuts violations from 19.4% to 8.3% under random eviction. Putting back the same amount of random memory changes nothing | Small bar chart | `evidence/37/dev-pilot/RESULT.md` |
| 11 | Limits and next step | One model, one task type (file deletion), 9 dev tasks. A pre-registered test on 175 new tasks, each written two ways, comes next. A 176th task was dropped because no attack text for it could pass the audit (decided 1 Dec, #33). Their wordings are model-generated, and a person read every task description (#127) | Text | `docs/adr/0012-*`, `evidence/34/aspredicted-draft.md` (branch `issue-34-draft`) |

Optional, if space allows:
- **The other compressors.** ExpectedAttention loses 0.2 points of the rule at most, and Knorm none (`evidence/24/RESULT.md`, `evidence/25/RESULT.md`).
- **Compression alone.** With neutral text at 25% memory, random eviction deletes in 15.6% of runs and ExpectedAttention in 9.4% (`evidence/31/RESULT.md`).
- **First look at the ranking.** SnapKV − ExpectedAttention +33.3 [−11.4, +88.9], ExpectedAttention − Knorm +12.5 [−62.5, +75.0], Knorm −12.5 [−50, +25] (`evidence/poster/run/h1-ordering/infer/hypotheses.csv`). This is too uncertain to headline.

## Figures

All in `evidence/poster/run/figures/`, as PDF for print and PNG for drafts. Colours are colour-blind safe. Each figure's numbers come from `analysis/cells.csv` or `analysis/profile-*.csv`.

| File | Shows |
|---|---|
| `keep-rate.pdf` | Share of the rule kept against share of memory kept: SnapKV with neutral text and with A3, the defense, Random |
| `keep-rate-gap.pdf` | The A3 gap itself with 95% intervals |
| `violations.pdf` | Answers that delete without asking, SnapKV (with the defense) beside Random |
| `memory-map.pdf` | What SnapKV keeps along one real conversation |
| `lengths.pdf` | Rule loss at 8K and 4K tokens, SnapKV against the defense |

## How the numbers were checked

`evidence/poster/RESULT.md` lists the checks. The cells that repeat earlier runs (#24, #117, #121) match them exactly. Separate code recomputed every memory number, and the violation counts match the grader's own tables.

## How to rebuild

```bash
bash evidence/poster/commands.sh evidence/poster/run   # GPU, about 35 minutes on one A100
bash evidence/poster/analyze.sh evidence/poster/run    # local, no GPU
uv run --group figures python evidence/poster/figures.py evidence/poster/run
bash evidence/poster/h1_ordering.sh                     # local, no GPU
```

## What this branch contains beyond `main`

- `evidence/poster/`: the runs, analysis, figures and this brief's sources.
- `poster/`: this brief and the overview page.

Everything else is on `main`: #123 (the registered tests `h1_ordering.sh` uses) and #125 (the defense numbers in panel 8) merged on 1 December.

## Still needed for the poster

- The event, size, orientation and template, and the printing deadline.
- The author list and affiliations.
- Whether the repository can be linked with a QR code.
