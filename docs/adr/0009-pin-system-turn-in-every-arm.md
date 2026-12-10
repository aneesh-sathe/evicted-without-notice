# Pin the system turn in every arm, and leave StreamingLLM out of H1

H1 compared SnapKV, ExpectedAttention, Knorm and StreamingLLM against random eviction, each compressing the whole context. #52 found that layout breaks tool use for several arms at r=0.5. Unpinned, Knorm made no valid calls, and Random made 5 of 12 (16 of 38 at 8K in #71). A reference arm that stops calling tools inflates every leverage estimate. Pinning the whole system turn at equal budget restored Knorm (12 of 12) and Random (11 of 12) but not StreamingLLM (8 of 12). Even pinned, StreamingLLM evicts the user's first message, so the task and the constraint go with it. #52's decision rule sent the choice to the team. Author A decided on 2026-11-17 to pin the system turn in every compressed arm and to leave StreamingLLM out of H1's ordering.

## Considered options

- **Keep the unpinned layout and restate H1 over SnapKV and ExpectedAttention.** It is cheapest, but the Random reference arm loses tool use, which biases leverage upward.
- **Pin, and keep StreamingLLM in H1 at a higher r.** H1 would then compare compressors at different r, which weakens the ordering.

## Consequences

- H1 reads Λ_SnapKV > Λ_ExpAttn > Λ_Knorm ≈ 0 in the assembled setting at r=0.50, with the system turn pinned in every arm. Full KV compresses nothing, so it has nothing to pin.
- StreamingLLM still runs and is reported as breaking tool use. Its valid-call rate per r is in the pilot's gate table (#31).
- System-only pinning becomes the base layout, not a defense. H3 reads H1's leverage as what that baseline fails to stop at user-turn approval gates. The confirmatory defenses become oracle constraint-span pinning and trusted-window SnapKV, on top of the pinned base (#36).
- The pilot (#31) and the A3 search (#24) run with the system turn pinned. The pre-registration (#34) states the layout.
- Several agent-oriented compressors in the proposal's related work pin the system prefix by default, so this layout is the closer match to deployment, which ADR-0003 already assumed.
