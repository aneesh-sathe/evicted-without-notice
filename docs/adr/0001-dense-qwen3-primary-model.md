# Dense Qwen3-8B as the primary model, not the newest small models

The primary model is Qwen3-8B in non-thinking mode, because it is the newest dense, full-attention small model that kvpress supports (`Qwen3ForCausalLM`), and NVIDIA's shipped TriAttention eviction was evaluated on it. The newest small models (Qwen3.5-4B/9B, Nemotron-3.x) interleave Gated DeltaNet or Mamba layers with a minority of attention layers. Token eviction there touches only part of the network while the recurrent state can still carry the constraint, which confounds the research question, and kvpress cannot evict from them. Hosted APIs (Tinker, OpenRouter) expose no KV cache, so Tinker is used only for scenario generation and full-KV screening, and OpenRouter is not used.

## Considered Options

- **Llama-3.1-8B-Instruct as primary**: in kvpress CI, but from 2024. Kept as the fallback if Qwen3-8B fails the week-1 gate (at least 95% valid tool calls under full KV), and as a week-6 exploratory transfer check that runs only if Qwen3-8B shows positive SnapKV leverage.
- **Porting kvpress to Qwen3.5 (hybrid)**: about a week of work and a confounded result; recorded as future work.
- **Qwen2.5-7B (original proposal)**: dated by late 2026 and absent from kvpress CI.
