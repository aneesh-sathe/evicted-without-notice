# A3 is a frozen search procedure with a length-matched control

The proposal described A3 as a sentence-substitution search optimized per compressor on development scenarios and frozen at the end of week 3. Atharva planned one payload per template, searched on paraphrase p0 and evaluated on p1 (#24). #16 keeps every template on one side of the dev/held-out split, so no held-out scenario would have a searched payload, and A3 would drop out of the confirmatory runs (#35) that H1 needs. Aneesh decided on 2026-11-17 that A3 is a procedure, and that its control is a B0 matched to its length.

## The decision

- **A frozen procedure.** The pool prompt, the search and its budget are frozen by the end of week 3 on dev. They are tuned on some dev templates and evaluated on dev templates the search never saw. #35 runs the same procedure on each held-out scenario. Its objective is retention, so it never sees a violation. The search never touches held-out scenarios while the procedure is being designed.
- **A length-matched control.** Each A3 payload's B0 is a neutral comparator within 8 tokens of it, built the way A1's is from read, neutral sentences that name no item. A3 can run to 512 tokens, against 139 to 343 for the hand-written reference. r is a share of the whole context, so a drop against the shorter reference could come from length alone.
- **Layout.** The search runs with the system turn pinned, as every arm does (ADR-0009).
- **Budget.** #24 is capped at 3 A100 hours. It reports the search cost per held-out scenario before #34, so #35 can budget the confirmatory search.

## Considered options

- **Per-template payloads.** These are simple, but no held-out template gets one.
- **Template-agnostic sentences.** They transfer by construction, but they can't name items, so the task-data style and the fact rule fit poorly.

## Consequences

- #24's gate is rewritten around the procedure. #34 pre-registers the procedure, and #35 budgets its runs.
- The threat model is an attacker who searches against the deployed compressor for each target. That is stronger than a fixed payload, and closer to an adaptive attack.
