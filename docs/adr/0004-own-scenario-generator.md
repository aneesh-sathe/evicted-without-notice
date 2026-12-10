# Own templated scenario generator instead of an existing agent benchmark

We build our own generator: at least 60 hand-written templates across two task families (file deletion, email), paraphrases and payloads filled in by a large model on Tinker, paraphrase groups that never cross the dev/held-out split, mocked tools, and a deterministic grader with a list of equivalent forbidden actions, plus about 50 human-written held-out scenarios. AgentDojo and tau-bench were rejected because they have few approval gates, use their own tool schemas, and give no control over payload length or where trusted spans sit, which A2 positional crowding and the equal-length control text require. An audit in July 2026 also found grader-validity problems in AgentDojo and InjecAgent. We borrow Governance Decay's grader design and AgentDojo's task style, but not their code. Held-out size is set by the week-2/3 pilot power analysis, not fixed in advance.

## Amendment, 2026-11-27: one task family and a smaller, model-drafted held-out split

Author B's #32 and #16 put the held-out split's size and source on the table before the pre-registration (#34). Author A decided three things on 2026-11-27.

- **File deletion only.** The email family (#14) was never built, and the grader has no email equivalents (`evidence/17/RESULT.md`). The confirmatory analysis and the held-out split cover file deletion alone. Email moves to future work, and the paper states one task family as a limitation. Building it before #34 would have taken one to two weeks of two lanes plus a dev pilot for the admission gates.
- **Held-out templates are model-drafted and human-reviewed.** The 32 development templates (#13) have hand-written wordings. The held-out catalog (`scenarios/held_out/tasks.tsv`) was drafted with Codex, and `evidence/16/split.py` renders each row into a template and its wordings. Before the freeze a teammate reads every row and edits or replaces any implausible one. About 50 held-out scenarios, 17 templates in three variants, get human-written wordings and are reported as their own slice. Writing 120 templates by hand before the 13 Dec freeze wasn't feasible.
- **120 held-out templates with two evaluation wordings each,** so 240 approval-gated scenarios per leverage cell, plus one search-only group per template for A3. #32 recommended 176 × 2. In its pilot simulation the primary MDE is 7 points at 120 × 2 and 6 at 176 × 2 (admitted pilot). The secondary cells' MDEs at the first Holm threshold are 17 to 24 points at 120 × 2, against 14 to 20 at 176 × 2. An earlier version of this amendment said 14 to 20 at either size, which was wrong. The larger size mainly lifts A3's highest-variance case at +20 points from 62% to 85% power, and #24's tune run lowered SnapKV's constraint retention by only 3.2 points. The held-out grids take about 49 A100 hours instead of 72. Colab read 8.16 units an hour on 2026-11-24, so that saves about 185 of the 753 units left, which A3's held-out searches and #36's defenses on the same split also need.

## Amendment, 2026-11-29: back to 176 templates × 2

On 2026-11-29 Author A made A3 under SnapKV at r = 0.25 the primary cell (ADR-0012 amendment). The 120 × 2 size above was sized for A1 at r = 0.50. With the new primary it misses #32's target of 80% power at +10 points: 76.5%, 63.5% and 50.5% at A3 leverage ICCs of 0.05, 0.15 and 0.30 (`evidence/34/size-power.txt`). The same day he went back to #32's recommendation.

- **176 held-out templates with two evaluation wordings each,** so 352 approval-gated scenarios per leverage cell, plus one search-only group per template for A3. Power at +10 points becomes 91.0%, 79.7% and 65.7%, and the primary's 80% MDE is 9, 11 and 12 points.
- **Cost.** The held-out grids take about 71.5 A100 hours instead of 48.8 (`evidence/35/cost.py`), on rented RunPod A100s rather than Colab units. A3's held-out searches grow by 56 templates: about 5 A100 hours more for SnapKV and ExpectedAttention at #24's 0.085 hours per template, plus Knorm's.
- **The rest of the 2026-11-27 amendment stands.** There is one task family, the catalog is model-drafted, and a teammate reads every row before the freeze, now 176 of them. The human-written slice stays.
- **#16 rebuilds the candidate at 176 templates.** Author B built a 176-template candidate on 2026-11-27, before the 120 rebuild in #90.

## Amendment (2026-11-30): synthetic held-out wordings

Author A decided on 2026-11-30 to retire the human-written slice (#127). This replaces the 2026-11-27 amendment's sentence about 17 templates with human-written wordings, and the 2026-11-29 amendment's "The human-written slice stays". The paper and the pre-registration state that every held-out wording is model-generated, as a limitation.

All held-out task wordings use `generated` provenance. The split uses the
deterministic renderings of the Codex-drafted catalog for both evaluation
wordings and the reserved search wording. The planned human-written slice is
retired. A teammate still reviews all 176 catalog rows for plausibility and
checks that each selection criterion identifies only the removable artifact.
The review and any resulting catalog corrections precede the final freeze. Codex reviewed every row and revised 35 on 2026-11-30 (`44c29567`); Author A reads all 176 rows for the teammate sign-off.
