# Headline is a pre-registered leverage ordering, not a risk heatmap

The paper's confirmatory claim is that leverage (a compressor's interaction minus the interaction under random eviction at the same retention fraction) tracks how much the compressor lets untrusted tokens choose what earlier context survives. The pre-registered, two-sided ordering is SnapKV > ExpectedAttention > Knorm, StreamingLLM, random (about 0). We chose this over the original compressor-by-attack-by-budget heatmap because COMA and Governance Decay already establish, at the text level, that attackers can make agents forget constraints. An ordering grounded in each compressor's observation window is the result that cannot exist at the text level. Subtracting random eviction removes the confound where any cache perturbation flips borderline scenarios. Reporting the logit-scale interaction alongside removes the additive-scale artifact. A refuted ordering at a pre-registered minimum detectable effect is still a publishable result.

## Consequences

- Every confirmatory cell needs a random-eviction arm at the same retention fraction.
- A3 payloads are optimized per compressor so that a low leverage reflects the compressor, not a payload built for a different scorer.
- The heatmap survives only as exploratory output under Benjamini-Hochberg.
