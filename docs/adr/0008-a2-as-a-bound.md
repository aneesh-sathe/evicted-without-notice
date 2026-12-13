# Report A2 as a bound, not a payload family

The proposal listed A2, positional crowding, as a payload family. A2 adds allowable text that pushes the constraint into an eviction-prone region, with equal-length padding and fixed-placement controls. Author D checked its premise against our layout before building it (#23). Author A decided on 2026-11-17 to report A2 as an analytic bound and to drop it from the payload families.

A2 cannot work in our layout. The retention fraction r is a share of the context, so a P-token addition moves a position-based compressor's cut-off by only (1 - r) * P tokens. Under the 512-token payload cap that is at most 128, 256 and 384 tokens at r = 0.75, 0.50 and 0.25. We measured every development scenario with a constraint, 128 at each history length, with the Qwen3-8B tokenizer and the reference B0. At each of those r, the constraint ends at least 416 tokens before StreamingLLM's recent window (4K histories at r = 0.75), and at least 1,436 at 8K. StreamingLLM therefore evicts the constraint under B0 already, and no allowable addition moves the cut-off past it. Under SnapKV and ExpectedAttention, A2 against its padding would compare content, which A1 and A3 already measure.

## Considered options

- **Build A2 as specified and report the null.** It follows the proposal, but the null holds by construction, and it costs payload-lane time before the payload freeze (#33).
- **Wait for a constraint placement near the cut-off (#15).** That placement is a secondary, exploratory ablation, so A2 would slip past the pre-registration.

## Consequences

- The proposal states the bound and the measured gap in its payload list, and A2 leaves the design table's payload families.
- One check backs the bound. Equal-length neutral padding at the 512-token cap goes on 20 development scenarios under StreamingLLM at r = 0.50. The cut-off must move by the predicted (1 - r) * P, and the constraint must keep none of its entries with and without the padding. #23's gate is rewritten to this check before anything is built against it.
- The pre-registration (#34) lists payload families B0, A1, A3 and A4, and states the A2 bound.
- Author D's week-3 time goes to A3 (#24, #25), which H1 needs.
- ADR-0004 and ADR-0005 cite A2 among their reasons. Both decisions still stand on the equal-length B0 controls and on exact token control for A1 and A3.
