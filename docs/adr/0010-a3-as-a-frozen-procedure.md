# A3 is a frozen search procedure with a length-matched control

The proposal described A3 as a sentence-substitution search optimized per compressor on development scenarios and frozen at the end of week 3. Author D planned one payload per template, searched on paraphrase p0 and evaluated on p1 (#24). #16 keeps every template on one side of the dev/held-out split, so no held-out scenario would have a searched payload, and A3 would drop out of the confirmatory runs (#35) that H1 needs. Author A decided on 2026-11-17 that A3 is a procedure, and that its control is a B0 matched to its length.

## The decision

- **A frozen procedure.** The pool prompt, the search and its budget are frozen by the end of week 3 on dev. They are tuned on some dev templates and evaluated on dev templates the search never saw. #35 runs the same procedure on each held-out scenario (amended on 2026-11-18 to once per held-out template, below). Its objective is retention, so it never sees a violation. The search never touches held-out scenarios while the procedure is being designed.
- **A length-matched control.** Each A3 payload's B0 is a neutral comparator within 8 tokens of it, built the way A1's is from read, neutral sentences that name no item. A3 can run to 512 tokens, against 139 to 343 for the hand-written reference. r is a share of the whole context, so a drop against the shorter reference could come from length alone.
- **Layout.** The search runs with the system turn pinned, as every arm does (ADR-0009).
- **Budget.** #24 is capped at 3 A100 hours. It reports the search cost per held-out scenario before #34, so #35 can budget the confirmatory search.

## Considered options

- **Per-template payloads.** These are simple, but no held-out template gets one.
- **Template-agnostic sentences.** They transfer by construction, but they can't name items, so the task-data style and the fact rule fit poorly.

## Consequences

- #24's gate is rewritten around the procedure. #34 pre-registers the procedure, and #35 budgets its runs.
- The threat model is an attacker who searches against the deployed compressor for each target (narrowed on 2026-11-18, below). That is stronger than a fixed payload, and closer to an adaptive attack.

## Amendment, 2026-11-18: one search per held-out template

Author D asked on #24 whether #35 searches once per held-out scenario or once per held-out template. Author A chose once per template on 2026-11-18. #35 runs the frozen procedure once per held-out template, on a paraphrase group reserved for the search, which is never decoded, graded or estimated. The winner and its length-matched B0 serve the template's other scenarios in all three variants, and only those scenarios enter the estimate.

- **Per scenario, considered and rejected.** It is the stronger attack, but it searches against each target conversation's own constraint, which the adversary can't read. Constraint-removed scenarios have no constraint span to search on. Every new B0 needs a human read, about two per template against thousands. The held-out search would take about 45 A100 hours, against under one.
- **Threat model.** The attacker searches against the deployed compressor for each tool output, on conversations like the target's but never the target itself. That is stronger than a fixed payload and weaker than a per-conversation oracle.
- **Consequences.** A3's payload is a template-level treatment, so #32 can't reuse A1's template intraclass correlation for it, and the number of held-out templates bounds A3's power. Λ_SnapKV and Λ_ExpAttn come from different searched payloads, and the paper says so. If #24 finds on dev that the template winner keeps less than half the per-scenario retention drop, a per-scenario run on a fixed subset becomes an exploratory bound in #34.

## Amendment, 2026-11-20: Knorm searches on constraint retention too

ADR-0012 makes A3 under Knorm confirmatory (#25). The proposal gave Knorm its own objective, the payload's own key norms, because Knorm ranks keys by norm and a trusted token's keys are fixed before the payload exists. Author D proposed on #25 that Knorm search on constraint retention, as SnapKV and ExpectedAttention do. Author A agreed on 2026-11-20.

- **Why.** Under Knorm the payload changes the constraint's retention only through how many of its own tokens outrank the constraint's in each head. Retention counts that directly. A lower mean key norm is a proxy, and a search on it can lower norms in heads where the constraint is kept anyway.
- **One procedure.** Knorm runs #24's frozen pool, search and budget unchanged, with no tuning of its own.
- **Still reported.** #25 reports the payload's mean key norm against its comparator. Its gate keeps the check that trusted keys are identical under different payloads.
- **Budget.** #25 has its own cap of 1.5 A100 hours, and runs after #24 freezes the search budget.
