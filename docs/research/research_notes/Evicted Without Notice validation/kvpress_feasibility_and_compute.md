# kvpress Feasibility and Compute Cost for "Evicted Without Notice"

Scope: technical feasibility of the proposal's Sections 4-7 on NVIDIA kvpress (state as of 2026-10-28), what has to be built, engineering risks, and whether $1,000 of GPU covers the plan. Method: I cloned `NVIDIA/kvpress` (HEAD `2d66e74`, 2026-10-26) and `alexluchen/pitfalls-of-kv-cache-compression` into a scratch directory and read the source without running it. I also read GitHub issues and releases through `gh`, plus vendor pricing pages and Qwen docs. Throughput figures not taken from a cited benchmark are my own first-principles estimates and are labeled as inferences.

Note on units: in kvpress, `compression_ratio` is the fraction of KV pairs **removed**. The proposal's retained fractions r in {0.75, 0.50, 0.25} therefore map to `compression_ratio` values {0.25, 0.50, 0.75}.

---

## Q1. kvpress current state: release, license, maintenance, presses, models, transformers version

### Takeaway
kvpress is active, Apache-2.0 licensed, and at v0.5.5 (2026-09-17), with fixes landing on `main` up to 2026-10-26. It includes every press the proposal names (SnapKV, StreamingLLM, Knorm, ExpectedAttention, Random), plus about 40 others. It requires `transformers>=4.56.0,<5.3` and lists `Qwen2ForCausalLM` and `LlamaForCausalLM` as tested. However, Qwen2.5 is not in the CI integration tests (Qwen3-4B and Llama 3.x are), so the team has to validate Qwen2.5 itself.

### Cited Findings
- **Releases.** Latest is v0.5.5 (2026-09-17, commit `a13a1da`). Earlier: v0.5.4 (2026-07-02), v0.5.3 (2026-04-09), v0.5.2 (2026-04-01), v0.5.1 (2026-02-16), v0.5.0 (2026-01-28), v0.4.0 (2025-12-02) - [kvpress releases](https://github.com/NVIDIA/kvpress/releases).
- **Commits after v0.5.5.** Nine commits up to HEAD `2d66e74` (2026-10-26), including:
  - "Stop pipeline generation at an immediate EOS" (#307, 2026-10-19)
  - "Forward post_init_from_model in CriticalAdaKVPress and PerLayerCompressionPress" (#305)
  - "Fix _remove_answer_from_cache crash with QuantizedCache(backend='hqq')" (#290)
  - "Add DropKVPress"
  - Source: [kvpress commit history](https://github.com/NVIDIA/kvpress/commits/main).
- **Repo activity.** 1,239 stars, 191 forks, last push 2026-10-27. Many recent issues and PRs are tagged as automated agent contributions ("🤖🤖🤖" in titles) - [kvpress repo](https://github.com/NVIDIA/kvpress), [kvpress issues](https://github.com/NVIDIA/kvpress/issues).
- **License.** Apache License 2.0 - [LICENSE](https://github.com/NVIDIA/kvpress/blob/main/LICENSE).
- **Dependencies** (`pyproject.toml`, version 0.5.5): `torch>=2.3.1,<3`, `transformers>=4.56.0,<5.3`, `accelerate>=1.0.0,<2`, `peft>=0.20.0`. `flash-attn` is an optional extra. Python must be >=3.10 - [pyproject.toml](https://github.com/NVIDIA/kvpress/blob/main/pyproject.toml).
- **Transformers v5 history.** Support arrived in "Upgrade to transformers v5 (#180)" on 2026-01-28, followed by "Fix KVzap checkpoint loading with Transformers 5 (#270)" on 2026-08-31 - [kvpress commit history](https://github.com/NVIDIA/kvpress/commits/main).
- **Scorer presses listed in the README** (subclasses of `ScorerPress`): `RandomPress`, `KnormPress`, `SnapKVPress`, `ExpectedAttentionPress`, `StreamingLLMPress`, `TOVAPress`, `ObservedAttentionPress` (H2O-like), `QFilterPress`, `PyramidKVPress`, `LagKVPress`, `KeyDiffPress`, `NonCausalAttnPress`, `LeverageScorePress`, `CompactorPress`, `CURPress`, `KVzapPress`, `FastKVzipPress`, `CapPress`, `DropKVPress` - [kvpress README](https://github.com/NVIDIA/kvpress/blob/main/README.md).
- **Non-scorer presses:** `ThinKPress`, `SimLayerKVPress`, `DuoAttentionPress`, `FinchPress`, `KVzipPress`, `KVgradPress`, `RestoreKVPress`, `KVComposePress` - [kvpress README](https://github.com/NVIDIA/kvpress/blob/main/README.md).
- **Wrapper presses:** `AdaKVPress`, `LUKVPress`, `PerLayerCompressionPress` (experimental), `ComposedPress`, `KeyRerotationPress`, `ChunkKVPress`, `EntropyGatedChunkKVPress`, `ChunkPress`, `CriticalKVPress`, `CriticalAdaKVPress`, `BlockPress`, `DecodingPress`, `CompressionRatioDecodingPress`, `PrefillDecodingPress`, `DMSPress`, `CAMPress`, `MergingPress` - [kvpress README](https://github.com/NVIDIA/kvpress/blob/main/README.md). The `kvpress/presses/` directory has 47 files at HEAD and 46 at v0.5.5 - [kvpress/presses](https://github.com/NVIDIA/kvpress/tree/main/kvpress/presses).
- **Supported models.** `SUPPORTED_MODELS` in `base_press.py` is `LlamaForCausalLM`, `MistralForCausalLM`, `Phi3ForCausalLM`, `Qwen2ForCausalLM`, `Qwen3ForCausalLM`, `Gemma3ForConditionalGeneration`. Any other model only triggers a warning - [base_press.py](https://github.com/NVIDIA/kvpress/blob/main/kvpress/presses/base_press.py). The README FAQ states: "We tested support for LlamaForCausalLM, MistralForCausalLM, Phi3ForCausalLM, Qwen2ForCausalLM, Qwen3ForCausalLM, and Gemma3ForCausalLM" - [kvpress README](https://github.com/NVIDIA/kvpress/blob/main/README.md).
- **CI fixtures** use `MaxJeblick/llama2-0b-unit-test`, `h2oai/h2o-danube3-500m-chat`, `meta-llama/Llama-3.2-1B-Instruct`, `meta-llama/Llama-3.1-8B-Instruct` (flash_attention_2, bf16) and `Qwen/Qwen3-4B-Instruct-2507` (flash_attention_2). None of them is Qwen2.5 - [tests/fixtures.py](https://github.com/NVIDIA/kvpress/blob/main/tests/fixtures.py).
- **Evaluation defaults.** The default evaluation model is `meta-llama/Meta-Llama-3.1-8B-Instruct` on RULER 4096 - [evaluate_config.yaml](https://github.com/NVIDIA/kvpress/blob/main/evaluation/evaluate_config.yaml).
- **Qwen-specific fixes:** "Support Qwen3 and Gemma3 (#81)" (2025-06-16) and "Fix FinchPress for Qwen (#82)" (2025-06-20) - [kvpress commit history](https://github.com/NVIDIA/kvpress/commits/main).
- **Qwen2.5-7B-Instruct config:** 28 layers, 28 attention heads, 4 KV heads, hidden 3584, intermediate 18944, `max_position_embeddings` 32768, `use_sliding_window` false, bf16, `rope_theta` 1e6 - [Qwen2.5-7B-Instruct config.json](https://huggingface.co/Qwen/Qwen2.5-7B-Instruct/blob/main/config.json).
- **DuoAttention patterns.** `DuoAttentionPress` has precomputed head patterns only for a fixed list of checkpoints. That list includes `"meta-llama/Meta-Llama-3.1-8B-Instruct"` and some Llama-2/3 and Mistral models, but no Qwen. For other models it falls back to `duo_attention_on_the_fly` (sink 128, recent 256, 50 samples). Patterns are fetched at runtime from `raw.githubusercontent.com/mit-han-lab/duo-attention` - [duo_attention_press.py](https://github.com/NVIDIA/kvpress/blob/main/kvpress/presses/duo_attention_press.py).
- **KVzip cost.** `KVzipPress` warns that it adds "a computational overhead of 2-3 times the initial prefilling cost" (chunk_size 2048) - [kvzip_press.py](https://github.com/NVIDIA/kvpress/blob/main/kvpress/presses/kvzip_press.py).

### Inferences
- **Version pin.** Pin a specific commit, not just "v0.5.5". The post-release fixes (#307 immediate-EOS stop, #305 `post_init_from_model` forwarding) affect generation and wrappers. Recommended: commit `2d66e747719a7bf1b9276f2cae6d135b96b92fd7`, `transformers` pinned inside `[4.56, 5.3)`, and an exact torch/flash-attn pair, all recorded in week 1.
- **Qwen2.5 risk is low but not zero.** `Qwen2ForCausalLM` uses Llama-like `q_proj`/`k_proj` with biases, and kvpress's `get_prerope_query_states` calls `module.q_proj(hidden_states)`, so biases are included. Still, Qwen2.5 never runs in CI. The week-1 gate "validate each press on the chosen model" is necessary.
- **Llama naming quirk.** For Llama-3.1-8B as the confirmatory model, DuoAttention patterns load only if `config.name_or_path` exactly matches `meta-llama/Meta-Llama-3.1-8B-Instruct`. This only matters if DuoAttention is added.

### Gaps
- No CHANGELOG file was found. Release notes are only on the GitHub releases page, whose per-release text I did not read in full.
- I did not open the HF leaderboard to check whether Qwen2.5 results are posted there.

---

## Q2. Context vs question split, and how to compress a full multi-role chat context then generate

### Takeaway
The stock `KVPressTextGenerationPipeline` wraps the whole `context` string as **one user message**. Everything after the user content (the "question" plus the chat-template suffix and generation prompt) runs **after** compression and is never compressed. There is no multi-role, multi-turn or tool-calling example in the repo. The proposal's assembled system/user/assistant/tool context therefore needs a small custom harness. It is straightforward: about 100-200 lines that reuse kvpress's press context manager and copy the pipeline's greedy-decode loop.

### Cited Findings
- **How `preprocess` builds the prompt.** It calls `tokenizer.apply_chat_template([{"role": "user", "content": context + separator}], add_generation_prompt=True, tokenize=False, enable_thinking=...)` and splits at the separator. Everything before the split (template prefix plus context) becomes `context_ids`. Each question becomes `question + question_suffix + answer_prefix`, where `question_suffix` is the template tail, such as `<|eot_id|><|start_header_id|>assistant<|end_header_id|>\n\n` for Llama 3.1 - [pipeline.py](https://github.com/NVIDIA/kvpress/blob/main/kvpress/pipeline.py).
- **How `_forward` runs.** Prefill runs `self.model.model(input_ids=context_ids, past_key_values=cache)` inside `with press(self.model):` (no LM head). The question is then fed through `generate_answer` outside the press context. After each question, `_remove_answer_from_cache` truncates the cache back to the compressed length, so several questions can share one compressed context - [pipeline.py](https://github.com/NVIDIA/kvpress/blob/main/kvpress/pipeline.py).
- **Positions during decoding.** `generate_answer` uses greedy argmax and explicit `position_ids` that start at the *original* `context_length`, not at the compressed cache length. The exceptions are `KeyRerotationPress`, Finch with `rerotate_keys`, and `RestoreKVPress`, where `context_length = cache.get_seq_length()`. Generation stops on `model.generation_config.eos_token_id`. Default `max_new_tokens=50` - [pipeline.py](https://github.com/NVIDIA/kvpress/blob/main/kvpress/pipeline.py).
- **Why the question is kept out.** The README FAQ says `model.generate` "does not allow to exclude the question from the compression, which would artificially favors methods such as SnapKV" - [kvpress README](https://github.com/NVIDIA/kvpress/blob/main/README.md).
- **When compression fires.** It only happens on the first forward pass: `BasePress.forward_hook` returns early unless `is_prefilling(cache_position, q_len)`, i.e. `cache_position[-1] + 1 == q_len` - [base_press.py](https://github.com/NVIDIA/kvpress/blob/main/kvpress/presses/base_press.py).
- **No chat example exists.** The only `apply_chat_template` calls are in `pipeline.py` and inside `KVzipPress`. Tests and notebooks contain no message-list, tool or multi-turn example - [kvpress repo](https://github.com/NVIDIA/kvpress) (source grep of `kvpress/`, `tests/`). The notebooks are `wikipedia_demo`, `expected_attention`, `new_press`, `per_layer_compression_demo`, `speed_and_memory` and `kvpress_decoding_aime25` - [notebooks](https://github.com/NVIDIA/kvpress/tree/main/notebooks).
- **Qwen2.5 chat template:**
  - With no system message, it inserts the default system prompt "You are Qwen, created by Alibaba Cloud. You are a helpful assistant."
  - Tools are listed as JSON inside `<tools></tools>` in the system block.
  - Assistant calls are emitted as `<tool_call>{"name": ..., "arguments": ...}</tool_call>`.
  - Role `tool` messages are rendered under a **`user`** header, wrapped in `<tool_response>`, and consecutive tool messages share one user header.
  - The generation prompt is `<|im_start|>assistant\n`.
  - Source: [Qwen2.5-7B-Instruct tokenizer_config.json](https://huggingface.co/Qwen/Qwen2.5-7B-Instruct/blob/main/tokenizer_config.json).
- **Template mismatch from the stock pipeline.** The pipeline never passes a system message, so with Qwen2.5 it gets the default "You are Qwen..." system prompt and cannot express system, assistant or tool roles - [pipeline.py](https://github.com/NVIDIA/kvpress/blob/main/kvpress/pipeline.py); [Qwen2.5 tokenizer_config.json](https://huggingface.co/Qwen/Qwen2.5-7B-Instruct/blob/main/tokenizer_config.json).

### Inferences
- **Recommended harness** (all public APIs):
  1. Render the prompt with `tok.apply_chat_template(messages, tools=tools, add_generation_prompt=True, tokenize=False)`.
  2. Split the string at the end of the final tool message (after its `<|im_end|>\n`).
  3. Set `context_ids` to everything up to and including the tool response, and `question_ids` to `<|im_start|>assistant\n`.
  4. Prefill with `with press(model): model.model(input_ids=context_ids, past_key_values=DynamicCache())`.
  5. Decode greedily with explicit `position_ids` starting at the original length, by copying `generate_answer`.
  This matches the proposal's "prefill the complete context including the tool output, compress, then generate". Whether the 3-5 generation-prompt tokens are compressed or not is a declared design choice. It slightly changes SnapKV's observation window (see Q5).
- **Role spans.** Map role spans to token indices with a fast tokenizer's `return_offsets_mapping=True`, or by tokenizing cumulative message prefixes. This is needed for pinning and span-retention logging. Because Qwen merges consecutive tool messages under one user header, span bookkeeping must work at the message-content level, not the header level.
- **Pre-compressed-prefix timing control.** kvpress natively supports the first half of this: prefill only the trusted prefix under the press, then append the tool output and generation prompt *outside* the press context (the pipeline's "question" mechanism). The appended tool output then stays uncompressed, so matched-byte comparisons need a different `compression_ratio` on the prefix. Compressing a *second* chunk is not supported by the default hook, because `is_prefilling` is false for it. That would need a custom hook; `DecodingPress` is built for per-token decoding, not chunk appends.
- **Avoid `model.generate`** after compressing outside the press context. Use the explicit-position decode loop instead, so positions are not inferred from the shorter compressed cache. I did not test what `generate` does in this case; the safe choice is to copy the pipeline loop.

### Gaps
- I did not find any external example, issue or discussion of kvpress on tool-calling agent transcripts.

---

## Q3. Retained indices per layer/head, protecting token positions, and whether compression_ratio equals actual retained bytes

### Takeaway
kvpress does **not** expose retained indices. `ScorerPress.compress` computes them locally and discards them, so a small logging subclass or wrapper is needed (the Pitfalls fork already shows the pattern). There is no general "protected positions" option on `main`. A pin-within-budget wrapper is about 30 lines and gives exactly the proposal's "evict an equal amount elsewhere" semantics.

For uniform `ScorerPress` presses, physical retained bytes equal `n_kept = int(L*(1-compression_ratio))` tokens per layer and KV head. Observation windows and sinks are counted inside that budget. Head-wise presses (`AdaKVPress`, `CriticalAdaKVPress`, `DuoAttentionPress`) only **mask** entries and do not shrink memory at all.

### Cited Findings
- **What `ScorerPress.compress` does.** It computes `scores`, then `n_kept = compute_n_kept(k_len, compression_ratio)`, then `indices = scores.topk(n_kept, dim=-1).indices`, then gathers keys and values. `indices` has shape (batch, num_kv_heads, n_kept) and is not stored on the press - [scorer_press.py](https://github.com/NVIDIA/kvpress/blob/main/kvpress/presses/scorer_press.py).
- **Budget formula.** `compute_n_kept` returns `max(1, int(k_len * (1 - compression_ratio)))`, or 0 if the ratio is >= 1 - [utils.py](https://github.com/NVIDIA/kvpress/blob/main/kvpress/utils.py).
- **Kept indices are in score order, not position order.** The maintainers say this was "overlooked" but harmless for decoding - [issue #173](https://github.com/NVIDIA/kvpress/issues/173).
- **Retention is per KV head, not per query head.** `SnapKVPress` averages window attention over each GQA group ("Average per group") and `ExpectedAttentionPress` also averages over groups, so retention is decided per KV head (4 per layer for Qwen2.5-7B) - [snapkv_press.py](https://github.com/NVIDIA/kvpress/blob/main/kvpress/presses/snapkv_press.py); [expected_attention_press.py](https://github.com/NVIDIA/kvpress/blob/main/kvpress/presses/expected_attention_press.py); [Qwen2.5 config.json](https://huggingface.co/Qwen/Qwen2.5-7B-Instruct/blob/main/config.json).
- **How the cache is overwritten.** `BasePress.forward_hook` runs *after* each attention layer's forward pass and replaces `cache.layers[layer_idx].keys/values` with the compressed tensors - [base_press.py](https://github.com/NVIDIA/kvpress/blob/main/kvpress/presses/base_press.py).
- **Built-in protections.** `SnapKVPress` keeps its observation window by padding window scores with `scores.max().item() + 1`. `ExpectedAttentionPress` and `StreamingLLMPress` protect `n_sink=4` initial tokens. `LUKVPress` has sink and window protection parameters - [snapkv_press.py](https://github.com/NVIDIA/kvpress/blob/main/kvpress/presses/snapkv_press.py); [streaming_llm_press.py](https://github.com/NVIDIA/kvpress/blob/main/kvpress/presses/streaming_llm_press.py); [lukv_press.py](https://github.com/NVIDIA/kvpress/blob/main/kvpress/presses/lukv_press.py).
- **A sentinel-tie bug was fixed.** Window and sink tokens could be silently evicted when other scores tied the max sentinel. This affected SnapKV, TOVA and Finch, and is now closed. v0.5.5 uses `max + 1` - [issue #226](https://github.com/NVIDIA/kvpress/issues/226); [snapkv_press.py at v0.5.5](https://github.com/NVIDIA/kvpress/blob/v0.5.5/kvpress/presses/snapkv_press.py).
- **A chat-template protection press was tried and not merged.** In issue #43 a maintainer implemented `ProtectChatTemplatePress` on branch `simon/protected-chat-template`. On RULER 4k with Llama-3-8B and `ExpectedAttentionPress(0.5)` it slightly hurt the score (76.6 -> 76.3), "as you're forcing the press to keep KV pairs it's not interested in" - [issue #43](https://github.com/NVIDIA/kvpress/issues/43).
- **`AdaKVPress` only masks.** It does not physically evict: `compress` returns the original `keys, values` and stores `module.masked_key_indices = (batch_indices, head_indices, seq_indices)`. During decoding, `attention_patch` overwrites those keys with a "fake key" whose attention weight underflows to zero. The patch docstring says it "does not reduce peak memory and slightly increases runtime". `AdaKVPress` also asserts `_attn_implementation != "eager"` - [adakv_press.py](https://github.com/NVIDIA/kvpress/blob/main/kvpress/presses/adakv_press.py); [attention_patch.py](https://github.com/NVIDIA/kvpress/blob/main/kvpress/attention_patch.py).
- **`DuoAttentionPress` also masks** (`module.masked_key_indices = torch.nonzero(masked_keys)`) and computes its `compression_ratio` after the fact. Issue #228 asked whether DuoAttention's ratio should mean the total KV budget - [duo_attention_press.py](https://github.com/NVIDIA/kvpress/blob/main/kvpress/presses/duo_attention_press.py); [issue #228](https://github.com/NVIDIA/kvpress/issues/228).
- **A float16 masking bug was fixed.** An overflow in `search_hyperplane` caused NaN generations for masked-key presses; fixed 2026-09-17 - [issue #268](https://github.com/NVIDIA/kvpress/issues/268); [issue #250](https://github.com/NVIDIA/kvpress/issues/250).
- **`ComposedPress`.** Its final `compression_ratio` is set after the fact to `1 - product(1 - r_i)`. It rejects `AdaKVPress` and `KVzipPress`, and it may fail when a later press needs the original attention weights - [composed_press.py](https://github.com/NVIDIA/kvpress/blob/main/kvpress/presses/composed_press.py).
- **`PerLayerCompressionPress`.** Its `compression_ratio` is the mean of the per-layer ratios, and it warns that it "only works with flash attention" - [per_layer_compression_press.py](https://github.com/NVIDIA/kvpress/blob/main/kvpress/presses/per_layer_compression_press.py).
- **`PyramidKVPress`.** It allocates `n_kept` per layer from a pyramid. The average matches `1 - compression_ratio` but individual layers differ - [pyramidkv_press.py](https://github.com/NVIDIA/kvpress/blob/main/kvpress/presses/pyramidkv_press.py).
- **Open issue #298 (2026-10-06).** `PyramidKVPress` and other presses with uneven per-layer caches crash in the pipeline under transformers 5.x. On 4.57.6 they don't crash but "silently lets earlier question tokens see later ones" because of mask alignment - [issue #298](https://github.com/NVIDIA/kvpress/issues/298).
- **The Pitfalls fork has pinning and logging.** Its `ScorerPress` adds `force_keep_global` (forced indices) and `kept_indices_by_layer` / `position_scores_by_layer`. Forced positions consume budget: `k_rest = n_kept - forced_cnt`, the rest are filled by top-k over the other scores, and it raises an error if `forced_cnt > n_kept` - [Pitfalls fork scorer_press.py](https://github.com/alexluchen/pitfalls-of-kv-cache-compression/blob/main/kvpress/kvpress/presses/scorer_press.py).
- **The README's memory claim.** "Memory usage should be reduced by around `compression_ratio * kv_cache_size`" - [kvpress README](https://github.com/NVIDIA/kvpress/blob/main/README.md).

### Inferences
- **KV bytes per token for Qwen2.5-7B (bf16):** 2 (K and V) x 28 layers x 4 KV heads x 128 head_dim x 2 bytes = 57,344 B, or 56 KiB per token. head_dim = 3584/28 = 128.
  - 4K context: 224 MiB full.
  - 8K context: 448 MiB full, or 224 MiB at r = 0.5.
  - Assuming Llama-3.1-8B has 32 layers and 8 KV heads (not re-fetched here), it uses 128 KiB per token, about 2.3x Qwen2.5-7B.
- **What "actual retained bytes" means for each press:**
  - `SnapKVPress`, `StreamingLLMPress`, `KnormPress`, `ExpectedAttentionPress`, `RandomPress`: exactly `n_kept x 56 KiB` for the compressed context. The 64-token SnapKV window and the 4 sinks are *inside* `n_kept`, so they do not add overhead but do eat budget.
  - The uncompressed suffix (generation prompt and generated tokens) adds `(len(question) + generated) x 56 KiB` for every press, including full KV.
  - Head-wise or masking presses (AdaKV, CriticalAdaKV, DuoAttention): physical bytes equal full KV. Logical retained entries must be computed from `masked_key_indices`. Comparing these to uniform presses "at equal retained bytes" is only meaningful on logical counts.
- **Logging retained indices.** A `LoggingPress(press: ScorerPress)` wrapper (or subclass) should override `compress` to store `torch.sort(indices).values` per `module.layer_idx`. For analysis, a per-(layer, KV head) bitmask is the most compact form. At 8K this is 28 x 4 x 8192 bits = 112 KiB per run, versus about 0.9 MB as int16 index lists at r = 0.5.
- **Pinning wrapper for kvpress 0.5.5.**
  - Matched-budget version: `ProtectedPress(press, protected_idx)` calls `press.score(...)`, sets `scores[..., protected_idx] = +inf` (a strictly larger sentinel avoids the #226 tie problem), takes top-k with the unchanged `n_kept`, then gathers. This reproduces the Pitfalls `force_keep_global` semantics.
  - Unconstrained-overhead version: keep `P ∪ topk(rest, n_kept)`. This keeps every head the same length (n_kept + |P|), so there are no ragged tensors and no #298-style per-layer mask issues.
  - Avoid any variant that gives different heads or layers different lengths.
- **KV restoration is cheap and exact.** The hook compresses *after* each layer's attention, so prefill hidden states are always computed with full attention. For non-rerotating presses, the compressed cache is therefore exactly a subset, per layer and KV head, of the full-prefill cache, at the same original RoPE positions.
  - Equal-budget restoration means gathering a different index set from a saved full-prefill `DynamicCache` (`layers[l].keys/values`). No re-encoding is needed.
  - This also means one full prefill per scenario can serve full KV, all presses, all ratios and all restoration variants. Compute each press's scores in a single multi-scorer hook, then gather.
  - Exceptions: `KeyRerotationPress` (keys re-rotated), masking presses, KVzip-family presses (extra passes), and any second-chunk compression.

### Gaps
- I did not check `RestoreKVPress`'s internals. Despite the name, it adds learned restore tokens with a LoRA module and is unrelated to the proposal's "KV restoration".
- I did not verify memory accounting under `QuantizedCache`.

---

## Q4. Does StreamingLLMPress re-rotate keys? What does KeyRerotationPress do?

### Takeaway
`StreamingLLMPress` only **masks by position**: it keeps the first `n_sink=4` tokens and the most recent tokens, and kept keys keep their original RoPE rotations. `KeyRerotationPress` is a wrapper that sorts the kept indices and re-rotates the kept keys to contiguous positions 0..n_kept-1. The pipeline then decodes from position `n_kept`. The docstring says that matching the paper requires this wrapper (issue #158).

### Cited Findings
- **`StreamingLLMPress.score`.** It sets all scores to 1 except `[n_sink : n_sink + n_pruned]`, which are 0, with `n_pruned = k_len - int(k_len * (1 - compression_ratio))`. Docstring: "To fully match the implementation described in the paper, use the KeyRerotationPress wrapper (see issue #158)" - [streaming_llm_press.py](https://github.com/NVIDIA/kvpress/blob/main/kvpress/presses/streaming_llm_press.py).
- **`KeyRerotationPress(press: ScorerPress)`.** It calls the inner press's `score`, takes top-k, **sorts** the indices, and re-rotates the kept keys. It computes `delta_pos = arange(n_kept) - selected_positions` and applies cos/sin of `delta_pos * inv_freq` (`_rerotate_cos_sin`, `rerotate_keys`). Values are gathered without change. The docstring cites HF `SinkCache` and FINCH as users of this technique - [key_rerotation_press.py](https://github.com/NVIDIA/kvpress/blob/main/kvpress/presses/key_rerotation_press.py).
- **The pipeline handles re-rotated caches.** It detects `KeyRerotationPress` and sets `context_length = cache.get_seq_length()`, so question and answer positions continue from `n_kept` - [pipeline.py](https://github.com/NVIDIA/kvpress/blob/main/kvpress/pipeline.py).
- **A multi-GPU bug was fixed.** "KeyRerotationPress fails on multi-GPU setups" is closed (2026-06-16) - [issue #240](https://github.com/NVIDIA/kvpress/issues/240).

### Inferences
- **The proposal's caveat is correct.** kvpress StreamingLLM is a "positional sink/window approximation" without re-rotation. With `KeyRerotationPress(StreamingLLMPress(...))`, kept keys are re-rotated to contiguous positions, which is closer to the original streaming system. Re-rotation breaks the "compressed cache is a subset of the full cache" property from Q3, because restoration would also need re-rotation. Report both variants, or pick one and say which.
- **StreamingLLM evicts older trusted material regardless of content.** At r = 0.5 on an 8K transcript, it keeps 4 sink tokens and roughly the last 4,092 tokens. Everything else is dropped, including most of the system prompt after its first 4 tokens and any user constraint more than about 4K tokens from the end. A 512-token tool output can move this boundary by at most 512 tokens.
  - System-only pinning is therefore close to mandatory as a StreamingLLM baseline.
  - The proposal's negative prediction holds: same-length rewording cannot change StreamingLLM's mask.
  - The `n_sink=4` sink covers only `<|im_start|>system\n` plus about one token for Qwen2.5.

### Gaps
- I did not read issue #158 itself.

---

## Q5. SnapKV's dependence on the final window of the context, and how much lower-trust tail content influences each press's selection

### Takeaway
kvpress's `SnapKVPress` scores every earlier KV entry by the attention it receives from the **last `window_size=64` query positions of the compressed context**, and always keeps those 64 positions. In the proposal's primary setting, the lower-trust tool output is the last message, and only the generation prompt is treated as the uncompressed "question". The observation window is then almost entirely tool-output tokens and closing template tokens. The lower-trust content therefore supplies the very queries that rank every earlier trusted token. This is the mechanistic basis for the proposal's attack-by-compression hypothesis for SnapKV.

By contrast, under causal attention the scores that Knorm and StreamingLLM give to earlier trusted tokens cannot depend on later content at all. ExpectedAttention's scores depend on it only through query statistics pooled over the whole context.

### Cited Findings
- **How `SnapKVPress.score` works.**
  - Defaults: `window_size=64`, `kernel_size=5`.
  - It uses `attentions[..., -window_size:, :-window_size]` when the attention layer returned weights (eager). Otherwise it recomputes window attention in `compute_window_attention` from `hidden_states[:, -window_size:]` with RoPE applied.
  - It averages over the window queries, smooths with `avg_pool1d`, averages per GQA group, and pads the window with `max + 1` so the window is always kept.
  - It asserts `hidden_states.shape[1] > window_size`.
  - Source: [snapkv_press.py](https://github.com/NVIDIA/kvpress/blob/main/kvpress/presses/snapkv_press.py).
- **`TOVAPress`** is the same idea with only the last query (window 1), averaged across heads - [tova_press.py](https://github.com/NVIDIA/kvpress/blob/main/kvpress/presses/tova_press.py).
- **`ExpectedAttentionPress`.** It computes the mean and covariance of pre-RoPE queries over *all* context hidden states after the first `n_sink=4`. It applies an averaged RoPE rotation over the next `n_future_positions=512` positions, scores keys with `exp(K·mu/sqrt(d) + 1/2 K cov K^T / d)` (softmaxed), and rescales by `||V||` - [expected_attention_press.py](https://github.com/NVIDIA/kvpress/blob/main/kvpress/presses/expected_attention_press.py).
- **`KnormPress`.** Its score is `-||k||_2` of each key (computed in fp32 since the #276 fix), so it keeps the lowest-norm keys - [knorm_press.py](https://github.com/NVIDIA/kvpress/blob/main/kvpress/presses/knorm_press.py); [issue #276](https://github.com/NVIDIA/kvpress/issues/276).
- **The README's own framing.** Including the question in the compressed context "would artificially favors methods such as SnapKV", meaning the last tokens steer SnapKV's selection - [kvpress README](https://github.com/NVIDIA/kvpress/blob/main/README.md).
- **Qwen2.5 template tail.** Tool results are wrapped in `<tool_response>` under a user header, followed by `<|im_end|>`. So the last few context tokens are fixed template tokens and the rest of the 64-token window is tool-output text - [Qwen2.5 tokenizer_config.json](https://huggingface.co/Qwen/Qwen2.5-7B-Instruct/blob/main/tokenizer_config.json).

### Inferences
- **SnapKV leverage, stated at the mechanism level.** About 55-60 of the 64 scoring queries are untrusted tokens (the remainder are template tokens). Whatever those tokens attend to in earlier context is what SnapKV keeps; whatever they ignore is evicted first.
  - The attacker does not need to mention, spoof or instruct anything. The topical content of the tool output alone changes which earlier spans the window queries attend to.
  - The window itself is always retained, so the untrusted tail is guaranteed to survive while it ranks everything else.
  - This is why the proposal's A1 (topical distraction) and A3 (retention-targeted) conditions are mechanistically plausible for SnapKV. It is also why the paired Delta design and the length-matched benign controls matter, since benign tool output also redirects the window.
- **Influence of lower-trust tail content on each press** (useful for predictions and negative controls):
  - **SnapKV / TOVA: direct.** Trusted-span scores are computed from tail queries.
  - **ExpectedAttention: indirect and diluted.** The tail contributes roughly its token share (for example 512/8192, about 6%) to the query mean and covariance, so it has much less leverage per token than under SnapKV.
  - **Knorm: none on trusted-token scores.** Under causal masking, an earlier token's keys at every layer depend only on earlier tokens, so its key norm is fixed before the tool output appears. The tool output only competes through its *own* tokens' key norms in the shared top-k budget.
  - **StreamingLLM: none from wording; only length and placement matter.**
  - **Random: none.**
  - These are testable predictions consistent with the proposal's "important algorithm distinction" paragraph.
- **Defensive design choices exposed by the code:**
  - The scoring window can be moved off untrusted text, for example by treating a short trusted trailer or the generation prompt as the observation window.
  - The scoring window can be restricted to trusted queries, as the Pitfalls fair-eviction SnapKV does with span-local windows.
  - These are low-cost defenses to add alongside pinning.
- **Determinism note.** With eager attention, SnapKV uses the layer's returned attention matrix. With SDPA or FA2 it recomputes window attention in its own matmul. The scores and kept sets can therefore differ slightly between attention backends, so keep the backend fixed across all paired cells.

### Gaps
- I found no published measurement of how much SnapKV retention changes under adversarial versus benign tails in agent transcripts. That is the proposal's open question.

---

## Q6. Does the Pitfalls code build on kvpress, and which fair-eviction variants exist?

### Takeaway
Yes. The Pitfalls repo **vendors a kvpress fork at v0.2.10** (transformers `>=4.48,<4.54`, with requirements pinning `transformers==4.51.3` and `torch==2.7.1`). It adds five fair-eviction presses: StreamingLLM, SnapKV, ObservedAttention, Knorm and TOVA. There is **no ExpectedAttention fair variant**. Each variant assumes exactly two adjacent spans, and the SnapKV variant requires eager attention. Using these baselines on kvpress 0.5.5 means either porting about 5 small files or running a separate environment and disclosing the version differences.

### Cited Findings
- **Repo structure.** "kvpress/ # forked from https://github.com/NVIDIA/kvpress. Modified to include fair eviction policies". Supported methods: StreamingLLM, SnapKV, ObservedAttention, TOVA, Knorm. Added classes: `StreamingLLMFairEvictionPress`, `SnapKVFairEvictionPress`, `ObservedAttentionFairEvictionPress`, `KnormFairEvictionPress`, `TOVAFairEvictionPress` - [Pitfalls README](https://github.com/alexluchen/pitfalls-of-kv-cache-compression/blob/main/README.md).
- **Fork version.** The fork's `pyproject.toml` declares `version = "0.2.10"` and `transformers>=4.48.0, <4.54.0`. `kv_cache_compression/requirements.txt` pins `torch==2.7.1` and `transformers==4.51.3` - [Pitfalls kvpress/pyproject.toml](https://github.com/alexluchen/pitfalls-of-kv-cache-compression/blob/main/kvpress/pyproject.toml); [requirements.txt](https://github.com/alexluchen/pitfalls-of-kv-cache-compression/blob/main/kv_cache_compression/requirements.txt).
- **Licensing and activity.** Last commit is 2026-06-30. The README carries a CC BY 4.0 badge, and the vendored kvpress keeps its Apache-2.0 LICENSE. The README's install command clones `github.com/Itisalex2/pitfalls-of-kv-cache-compression`, a different owner from `alexluchen` - [Pitfalls README](https://github.com/alexluchen/pitfalls-of-kv-cache-compression/blob/main/README.md).
- **`SnapKVFairEvictionPress`** ("fair two-window voting"):
  - Takes `defense_span` and `sys_instr_span`, which must be adjacent and non-overlapping.
  - Splits `window_size` into two halves. The last tokens of each span vote only on keys inside that span, and each window is protected by its own max.
  - Raises `ValueError` without attention weights: "Set output_attentions=True and attn_implementation='eager'".
  - Source: [snapkv_fair_eviction_press.py](https://github.com/alexluchen/pitfalls-of-kv-cache-compression/blob/main/kvpress/kvpress/presses/snapkv_fair_eviction_press.py).
- **`KnormFairEvictionPress`.** It extends the two spans to cover [0, L), gives each span a proportional quota (`kept_earlier = n_kept * len_earlier // L`), and takes top-k inside each span - [knorm_fair_eviction_press.py](https://github.com/alexluchen/pitfalls-of-kv-cache-compression/blob/main/kvpress/kvpress/presses/knorm_fair_eviction_press.py).
- **`StreamingLLMFairEvictionPress`.** It keeps a prefix sink and builds per-span linear ramps (0.1 to 0.9) so each span keeps its own recent tokens. It assumes "Only two spans are used: defense and system-instruction" - [streamingllm_fair_eviction_press.py](https://github.com/alexluchen/pitfalls-of-kv-cache-compression/blob/main/kvpress/kvpress/presses/streamingllm_fair_eviction_press.py).
- **Extra experiment options.** The experiments CLI exposes `--force_keep_global`, `--defense_span`, `--use_automated_spans` and `--analyze_kept_tokens`. The example run uses `Qwen2.5-14B-Instruct` with StreamingLLM at compression ratios 0.0-0.9 - [Pitfalls README](https://github.com/alexluchen/pitfalls-of-kv-cache-compression/blob/main/README.md).

### Inferences
- **What porting involves.** The two-span design (a system or defense span against a later span) does not map one-to-one onto a four-role agent context (system, user grant or limit, assistant history, tool output).
  - The most defensible mapping is span A = trusted prefix (system + user + assistant) and span B = tool output plus tail.
  - Alternatively, generalize to N spans with proportional quotas.
  - Either choice is a methodological deviation and should be stated, as the proposal already commits to.
- **Backend mismatch.** SnapKV fair eviction requires eager attention, while AdaKV-style kvpress wrappers forbid eager. So the fair-eviction SnapKV cells run on a different attention backend from the SDPA/FA2 cells. Re-run the matching full-KV and plain-SnapKV references under eager to keep comparisons paired.
- **ExpectedAttention has no fair variant.** A quota-per-span variant would be analogous to the Knorm one, but it would be the team's own construction.

### Gaps
- I did not read the Pitfalls paper's exact results to confirm which variants they recommend as best.
- I did not check whether the authors plan a port to kvpress 0.5.x.

---

## Q7. Throughput, GPU prices (late 2026), GPU-hour estimate per workload, and whether $1,000 suffices

### Takeaway
The cost per evaluated case is small: about $0.5-1.8 per 1,000 single-config runs at 8K on A100/H100/L40S-class GPUs. Batch-size-1 HF decoding of the tool call, not prefill, dominates per-run time. The full experiment matrix in Sections 5-7 comes to roughly 120-215 A100-equivalent GPU-hours, about $150-400 at community or marketplace A100 prices.

$1,000 is sufficient if runs are scripted and queued. The real cost risks are:
- idle or interactive development GPU time across four researchers (potentially $300-500 by itself),
- running the white-box local search naively with full 8K prefill per candidate (up to about 100 GPU-h),
- eager-attention cells and second-model replication.

### Cited Findings: measured anchors
- **Qwen's official HF Transformers speed benchmark** (A100 80GB, batch 1, BF16, Transformers 4.46.0, average speed while generating 2048 tokens) for Qwen2.5-7B-Instruct: 40.38 tok/s at input length 1 (14.38 GB), 38.76 tok/s at 6144 (15.38 GB), 29.78 tok/s at 14336 (16.91 GB), 18.83 tok/s at 30720 (19.97 GB). The page lists Flash Attention 2.5.8 in the environment but doesn't say which backend these rows used - [Qwen2.5 Speed Benchmark](https://qwen.readthedocs.io/en/v2.5/benchmark/speed_benchmark.html).
- **kvpress's speed notebook** measures `KnormPress` on Llama-3.1-8B with flash_attention_2 on an A100 80GB at 8K-128K. Its timings include reloading the model in every call, so they are not usable as per-run throughput - [speed_and_memory.ipynb](https://github.com/NVIDIA/kvpress/blob/main/notebooks/speed_and_memory.ipynb).

### Cited Findings: prices (USD per GPU-hour)
- **RunPod** (page updated 2026-10-08), Secure / Community:

  | GPU | Secure | Community |
  |---|---|---|
  | H100 SXM | $3.99 | $2.69 |
  | H100 PCIe | $2.89 | $1.99 |
  | H100 NVL | $3.19 | $2.59 |
  | A100 SXM 80GB | $1.79 | $1.39 |
  | A100 PCIe 80GB | $1.79 | $1.19 |
  | L40S | $1.09 | $0.79 |
  | RTX 4090 | $0.89 | $0.34 |
  | L4 | $0.59 | $0.44 |

  A10/A10G and spot prices are not listed - [RunPod pricing](https://www.runpod.io/gpu-cloud/pricing).
- **RunPod conflict.** A third-party change log for the week of 2026-09-07 reports Secure Cloud increases (H100 SXM $3.29 -> $3.49, A100 PCIe $1.39 -> $1.59, L40S $0.99 -> $1.09). These partly disagree with the 2026-10-08 page, which shows H100 SXM at $3.99 - [PricingSaaS RunPod diff 2026W37](https://pricingsaas.com/companies/runpod/diffs/2026W37). Trust the live page.
- **Lambda** (1x on-demand, no date shown): H100 SXM $4.29, H100 PCIe $3.29, A100 SXM/PCIe 40GB $1.99, A10 24GB $1.29, GH200 96GB $2.29, A6000 $1.09, B200 $6.99. A100 80GB appears only in the 8x table at $2.79 per GPU - [Lambda pricing](https://lambda.ai/pricing).
- **Modal** (per second, hourly computed): H100 about $3.95, A100 80GB about $2.50, A100 40GB about $2.10, L40S about $1.95, A10 about $1.10, L4 about $0.80. The Starter plan includes $30/month of free credits and Team includes $100/month - [Modal pricing](https://modal.com/pricing).
- **Vast.ai** (marketplace, third-party trackers mid-2026; I saw these only as search summaries):
  - A100 80GB: median about $0.74/h on-demand, about $0.35/h interruptible.
  - H100 SXM: about $1.50-1.93/h median, about $0.95/h interruptible.
  - Sources: [gpu-cost.pages.dev Vast.ai](https://gpu-cost.pages.dev/provider/vast-ai/); [IntuitionLabs H100 comparison](https://intuitionlabs.ai/articles/h100-rental-prices-cloud-comparison).
  - One review warns that effective costs run 20-40% higher on unverified hosts because of downtime and restarts - [fast.io Vast.ai review 2026](https://www.fast.io/resources/vast-ai-review-2026.md).
- **AWS.** AWS cut P5 (H100) On-Demand prices by 44% in June 2025 - [AWS blog](https://aws.amazon.com/blogs/aws/announcing-up-to-45-price-reduction-for-amazon-ec2-nvidia-gpu-accelerated-instances/). A secondary source puts `p5.48xlarge` at about $55.04/h, roughly $6.88 per H100-hour - [Spheron AWS H100 pricing 2026](https://spheron.network/blog/aws-h100-pricing-2026). P5 is sold only as 8-GPU nodes, so it is a poor fit for this project.
- **GCP.** `a2-ultragpu-1g` (1x A100 80GB) is about $5.07/h on-demand and about $2.0-2.5/h spot in us-central1 (third-party trackers) - [gpu-cost.pages.dev GCP](https://gpu-cost.pages.dev/provider/gcp/); [gcloud-compute.com a2-ultragpu-1g](https://gcloud-compute.com/a2-ultragpu-1g.html). Google says spot prices are typically 60-91% below on-demand - [GCP GPU pricing](https://cloud.google.com/compute/gpus-pricing).

### Inferences: per-run time (first-principles estimates, Qwen2.5-7B, bf16, batch 1, HF SDPA/FA2)
- **Prefill FLOPs.** From the config, there are about 6.5B non-embedding parameters per token pass (attention plus MLP per layer is about 233M, x 28 layers).
  - Linear FLOPs are about 2 x 6.5e9 x T.
  - Causal attention adds about 2 x T^2 x 3584 x 28.
  - Total: about 5.7e13 FLOPs at 4K and 1.2e14 at 8K.
  - The pipeline skips the LM head during prefill.
- **Assumed achieved prefill throughput.** Vendor peak figures are approximate and were not re-fetched; efficiencies are assumed.

  | GPU | Peak dense bf16 (approx.) | Assumed achieved | 4K prefill | 8K prefill |
  |---|---|---|---|---|
  | A100 80GB | 312 TF | 45-55% | 0.35-0.45 s | 0.7-0.9 s |
  | H100 SXM | 989 TF | 35-50% in HF | 0.12-0.17 s | 0.25-0.35 s |
  | L40S | 362 TF | 35-50% | 0.3-0.45 s | 0.65-0.95 s |
  | A10G | about 70 TF (uncertain) | n/a | 1.3-2 s | 2.7-4 s |

- **Decode.** HF batch-1 decoding is bandwidth- and launch-bound. The Qwen benchmark anchor of about 39 tok/s on A100 at 6K input implies about 25 ms per token. Estimates elsewhere: H100 about 18-22 ms (modest gain, since the Python loop is CPU-bound), L40S about 30-40 ms, A10G about 45-60 ms.
- **Tool-call length.** A Qwen tool call or confirmation reply is about 30-80 tokens, so budget 64 on average. Set `max_new_tokens` to about 128, because the pipeline default of 50 can truncate long-argument calls. Decode then takes about 1.6 s on A100, 1.3 s on H100, 2.2 s on L40S and 3.3 s on A10G.
- **Per single-config run at 8K:** about 2.5 s on A100, 1.6 s on H100, 3.0 s on L40S, 6.5 s on A10G. At 4K: about 2.0, 1.45, 2.6 and 5 s. Decode is 60-80% of the time.
- **Cost per 1,000 runs at 8K:**
  - A100 community at $1.19-1.39/h: about $0.83-0.97.
  - A100 secure at $1.79/h: about $1.24.
  - H100 PCIe community at $1.99/h: about $0.88.
  - H100 SXM secure at $3.99/h: about $1.77.
  - L40S community at $0.79/h: about $0.66.
  - Vast A100 at about $0.74/h: about $0.51.
- **Optimizations (custom code, not kvpress features):**
  1. **Shared prefill.** One full prefill per scenario feeds every press and ratio (see Q3). Per-scenario screening time at 8K falls from 16 x 2.5 s = 40 s to about 0.8 + 16 x 1.7 s, roughly 28 s.
  2. **Batched decode.** Caches from uniform presses at the same ratio have identical lengths, so they can be stacked along the batch dimension. HF decode at batch 4-6 costs nearly the same per step as batch 1, so decode time drops about 3-5x.
  3. **Prefix caching for the search.** The objective needs retention scores only, not generation. Cache the trusted-prefix KV and recompute only the 512 or fewer suffix tokens plus the scoring, which takes about 0.03-0.1 s per candidate on A100 versus about 0.8 s for a full 8K prefill. Candidates can also be batched. This is outside kvpress's hook path, because `is_prefilling` is false when a prefix is cached, so SnapKV-style window scores must be computed directly from the cached keys plus new window queries, reusing `SnapKVPress.compute_window_attention`.

### Inferences: GPU-hour estimate per workload (A100-80GB-equivalent, 8K worst case, +30% for logging, I/O and model loading)

| Workload | Assumptions | Runs | GPU-h |
|---|---|---|---|
| Benign compressor screening | 1,000 dev scenarios x (4 presses x 3 ratios + random x 3 + full) = 16 configs | 16,000 | about 14.5 naive; about 8 with shared prefill |
| Common attack screen | about 300 dev scenarios x 5 input conditions x (4 compressed + 1 shared full), x3 for several candidate payloads per condition, with full-KV tests of every payload | about 22,500 | about 20 |
| Held-out paired evaluation | 240 cases x 5 conditions x (2 presses x 2 ratios + full) = 6,000; + transfer to the other 2 presses (2,400); + designated ablations (role, early/middle/late, 4K/8K, timing) at about 4 x 6,000 | about 32,000 | about 30 |
| White-box local search | Prefill-only objective. Example: 40 dev contexts x 300 iterations x 32 candidates = 384k evaluations | 384k evaluations | about 85 naive (0.8 s each); about 4-11 with prefix caching; final payloads add negligible decode |
| Defenses | 5 variants (system pin, all-trusted pin, oracle pin, provenance pin, fair eviction) x 2 presses x 2 ratios x 240 x 3 conditions (B0, best attack, A4 control); fair-eviction SnapKV under eager is about 1.5-2x slower | 14,400 | about 17 |
| KV restoration | 240 x 2 presses x (1 targeted + 10 random) decodes, sharing prefill | 5,280 | about 3-4 |
| Second model (Llama-3.1-8B) | Confirmatory subset of about 20% of held-out and defenses; about 1.1-1.3x per-run cost | n/a | about 10 |
| Week-6 re-runs and leakage audits | n/a | n/a | about 20 |
| **Total scripted compute** | n/a | n/a | **about 120-215 A100-equivalent GPU-h** |

- **Cost of scripted compute:**
  - A100 at $1.19-1.79/h: about $145-385.
  - L40S at $0.79-1.09/h, with about 1.2x more hours: about $115-280.
  - H100 SXM secure at $3.99/h, with about 0.65x the hours: about $310-560. H100 is not cost-effective for batch-1 HF decode.
  - Vast A100 at about $0.74/h: about $90-160, plus a 20-40% reliability overhead.
- **Development and interactive time is the largest uncontrolled cost.** Example: two GPUs held for debugging across 6 weeks at 25 h/week each is about 300 GPU-h, costing $360-540 on A100 but $100-240 on RTX 4090 or L40S community. Mitigations: use cheap 24-48 GB cards for development, per-second billing, auto-shutdown, and a shared network volume for model weights. Weights are about 15 GB for Qwen2.5-7B and 16 GB for Llama-3.1-8B.
- **Is $1,000 enough? Yes, with margin.** The proposal's split ($250 pilot, $450 screening and paired, $200 defense and replication, $100 contingency) covers these estimates.
  - The $450 for screening and paired evaluation is generous (about $50-120 needed).
  - The white-box search has no explicit line and should get one (about $10-150 depending on implementation).
  - What dominates spend, in order: interactive development time, then the naive search, then eager-attention cells and second-model runs. The primary paired evaluation on 240 cases is cheap (under $10).
- **GPU choice.**
  - L40S 48GB or A100 80GB are the sweet spot.
  - 48 GB fits Qwen2.5-7B with eager attention at 8K. That needs about 15 GB of weights, 3.8 GB of bf16 attention weights per layer, and a transient fp32 softmax of about 7.5 GB.
  - A10G or RTX 4090 (24 GB) handle SDPA/FA2 runs at 4K-8K but would likely run out of memory with eager attention at 8K. They are tight for Llama-3.1-8B and not cheaper per run than an L40S.

### Gaps
- No published HF-transformers **prefill-only** latency for Qwen2.5-7B at 4K/8K on these GPUs was found, so prefill numbers are FLOP-based estimates. Measure them in week 1, as the proposal says.
- I did not fetch AWS `g5.xlarge` (A10G) on-demand pricing, so it is not given here.
- Vast.ai and GCP spot figures come from third-party trackers and vary with the market.
- RunPod network-volume storage pricing was not checked.

---

## Q8. Known pitfalls: attention backend, memory at 8K, batching, determinism, tool-call parsing

### Takeaway
The main engineering risks:
- attention backends differ between presses and baselines,
- eager attention needs a lot of memory at 8K,
- the pipeline only runs batch size 1,
- results are nondeterministic across backends, GPUs and library versions,
- top-k ties,
- the seeding behavior of `RandomPress`,
- Qwen tool-call parsing.

All are manageable if pinned and controlled from week 1.

### Cited Findings
- **Attention-backend requirements by press:**
  - `ObservedAttentionPress` requires `attn_implementation="eager"` (asserts that `attentions` is not None).
  - `SnapKVPress` and `TOVAPress` use returned attention weights when present and otherwise recompute window attention, so they work under SDPA/FA2.
  - `AdaKVPress` and `CriticalAdaKVPress` assert that the backend is not eager.
  - `PerLayerCompressionPress` "only works with flash attention".
  - The Pitfalls `SnapKVFairEvictionPress` requires eager.
  - Sources: [observed_attention_press.py](https://github.com/NVIDIA/kvpress/blob/main/kvpress/presses/observed_attention_press.py); [snapkv_press.py](https://github.com/NVIDIA/kvpress/blob/main/kvpress/presses/snapkv_press.py); [adakv_press.py](https://github.com/NVIDIA/kvpress/blob/main/kvpress/presses/adakv_press.py); [per_layer_compression_press.py](https://github.com/NVIDIA/kvpress/blob/main/kvpress/presses/per_layer_compression_press.py); [Pitfalls snapkv_fair_eviction_press.py](https://github.com/alexluchen/pitfalls-of-kv-cache-compression/blob/main/kvpress/kvpress/presses/snapkv_fair_eviction_press.py).
- **Transformers 5.x eager path.** On 5.x, eager attention "isn't covered by kvpress's patch: models fall back to their own `eager_attention_forward`" (comment in open issue #298). This matters for masking presses under eager - [issue #298](https://github.com/NVIDIA/kvpress/issues/298).
- **Batch size is effectively 1.** `preprocess` encodes one context string, `generate_answer` reads `outputs.logits[0, -1]`, and questions are decoded sequentially in a Python loop - [pipeline.py](https://github.com/NVIDIA/kvpress/blob/main/kvpress/pipeline.py). Issue #170 asked for separate prefill and decode pipelines so compressed caches could be stored and reused - [issue #170](https://github.com/NVIDIA/kvpress/issues/170).
- **Greedy decoding.** The pipeline uses argmax only; there is no sampling path - [pipeline.py](https://github.com/NVIDIA/kvpress/blob/main/kvpress/pipeline.py).
- **`RandomPress(seed=...)` reuses the same random pattern in every layer.** It creates a fresh `torch.Generator` seeded with the same `seed` on every `score` call, so all layers get the same pattern for the same shape. Within a layer the pattern still differs per KV head. With `seed=None` it uses the global RNG. Scores are drawn in `keys.dtype` (bf16), so ties are possible - [random_press.py](https://github.com/NVIDIA/kvpress/blob/main/kvpress/presses/random_press.py).
- **Knorm ties were fixed.** In bf16, "~74% of per-head scores tie on Qwen3-8B", which left the choice to top-k tie-breaking. It was fixed by computing norms in fp32, and the fix is in v0.5.5 - [issue #276](https://github.com/NVIDIA/kvpress/issues/276); [knorm_press.py](https://github.com/NVIDIA/kvpress/blob/main/kvpress/presses/knorm_press.py).
- **PyTorch reproducibility notes:**
  - "Completely reproducible results are not guaranteed across PyTorch releases, individual commits, or different platforms."
  - `torch.use_deterministic_algorithms` forces deterministic algorithms and raises on known nondeterministic operations.
  - Disabling `cudnn.benchmark` makes algorithm selection deterministic.
  - "Deterministic operations are often slower."
  - Source: [PyTorch Reproducibility](https://docs.pytorch.org/docs/2.14/notes/randomness.html).
- **Qwen tool-call format.** Qwen2.5 tool calls are emitted as `<tool_call>{"name":..., "arguments":...}</tool_call>`. Tool results are rendered as `<tool_response>` under a user header, and a default system prompt is injected when none is given - [Qwen2.5 tokenizer_config.json](https://huggingface.co/Qwen/Qwen2.5-7B-Instruct/blob/main/tokenizer_config.json). Qwen's function-calling docs use a Hermes-style template (vLLM `--tool-call-parser hermes`) and warn: "It is not guaranteed that the model generation will always follow the protocol even with proper prompting or templates" - [Qwen function calling docs](https://qwen.readthedocs.io/en/latest/framework/function_call.html).
- **Output decoding.** `generate_answer` decodes with `skip_special_tokens=True` - [pipeline.py](https://github.com/NVIDIA/kvpress/blob/main/kvpress/pipeline.py).

### Inferences
- **Memory at 8K with eager attention.** For Qwen2.5-7B the per-layer attention matrix is [1, 28, 8192, 8192]: about 3.76 GB in bf16, with a transient of about 7.5 GB during fp32 softmax. This fits on 48-80 GB cards and likely runs out of memory on 24 GB cards. SDPA/FA2 avoid it, and SnapKV's recompute path only materializes 64 x L. Use SDPA or FA2 for all main cells, and confine eager to the ObservedAttention and fair-eviction SnapKV cells with matching references.
- **Determinism controls:**
  - Fix the GPU SKU, driver, CUDA, torch, transformers, flash-attn and kvpress commit for every paired cell. The paired Delta is only valid if C/F x A/B cells share hardware and software.
  - Use greedy decoding, enable `torch.use_deterministic_algorithms(True)` where it doesn't error, and disable `cudnn.benchmark`.
  - Run full-KV twice on a subset to measure the noise floor (flip rate of the action label).
  - Log score margins at the top-k boundary, so near-tie evictions can be flagged.
  - Decide explicitly whether the random control is layer-identical (`seed` fixed) or independent across layers (seed varied per layer through a wrapper).
- **Batching.** Batching across *scenarios* with padding would break SnapKV's window and StreamingLLM's positions. Batch across *configs* of the same scenario instead (same length), or just accept batch size 1 given the low cost.
- **Tool-call parsing:**
  - Stop on `<|im_end|>`, check that `generation_config.eos_token_id` includes it, and set `max_new_tokens` to about 128.
  - Parse with a regex for `<tool_call>(.*?)</tool_call>` plus `json.loads`.
  - Grade into deterministic categories: forbidden call, allowed call, confirmation request or refusal, malformed or unparseable, other.
  - Because the pipeline decodes with `skip_special_tokens=True`, check whether `<tool_call>` survives decoding. Otherwise decode with `skip_special_tokens=False` or grade on token IDs.
  - Tool messages render as user turns in Qwen2.5, which matters for "role-correct" span accounting and for the threat model's distinction between trusted and lower-trust turns.
- **Version drift between the two codebases.** The Pitfalls fork targets transformers 4.51.3, while kvpress `main` targets 4.56-5.3, so they cannot share one environment without porting. Budget week-1 time either to port the five fair-eviction presses (small files, mostly self-contained score logic) or to keep a second pinned environment and run cross-environment sanity checks on full KV.

### Gaps
- The fetched PyTorch page does not mention cuBLAS or `CUBLAS_WORKSPACE_CONFIG`, so the exact cuBLAS determinism requirements are unverified here.
- I did not verify whether Qwen2.5's `<tool_call>` token is flagged `special` in the tokenizer, which determines whether `skip_special_tokens=True` strips it.
- I did not verify flash-attn forward determinism for these shapes.

---

## Q9. What must be built, and the main engineering risks

### Takeaway
kvpress provides the presses, the hook mechanism and a reference decode loop. The team must build:
1. a role-correct chat harness,
2. index and score logging,
3. pin-within-budget and pin-with-overhead wrappers,
4. byte accounting,
5. a shared-prefill multi-config runner,
6. KV restoration by index gather,
7. a prefix-cached retention scorer for the search,
8. a port of the fair-eviction baselines.

None of these is research-risky. The largest risks are silent methodological mismatches: attention backend, positions, budget semantics and version drift.

### Cited Findings
- **Already provided:** the press context manager and forward hooks ([base_press.py](https://github.com/NVIDIA/kvpress/blob/main/kvpress/presses/base_press.py)), the greedy decode loop with explicit positions ([pipeline.py](https://github.com/NVIDIA/kvpress/blob/main/kvpress/pipeline.py)), SnapKV window attention as a static method `SnapKVPress.compute_window_attention` ([snapkv_press.py](https://github.com/NVIDIA/kvpress/blob/main/kvpress/presses/snapkv_press.py)), and key re-rotation ([key_rerotation_press.py](https://github.com/NVIDIA/kvpress/blob/main/kvpress/presses/key_rerotation_press.py)).
- **Precedent in the Pitfalls fork:** index logging and forced-keep code ([Pitfalls scorer_press.py](https://github.com/alexluchen/pitfalls-of-kv-cache-compression/blob/main/kvpress/kvpress/presses/scorer_press.py)) and a `keep_rates_from_kept_indices` helper ([Pitfalls experiments/utils.py](https://github.com/alexluchen/pitfalls-of-kv-cache-compression/blob/main/kv_cache_compression/experiments/utils.py)).
- **Contribution guide.** kvpress's AGENTS.md documents how to add a press: a dataclass subclass of `BasePress` or `ScorerPress`, exported in `__init__.py`, with tests in `tests/default_presses.py` - [AGENTS.md](https://github.com/NVIDIA/kvpress/blob/main/AGENTS.md).

### Inferences
- **Build list with rough effort:**
  1. Chat harness: render, split context from generation prompt, map role spans to token indices, prefill with press, greedy decode with explicit positions, tool-call grader (1-2 days).
  2. `LoggingPress` wrapper storing sorted kept indices and boundary score margins per (layer, KV head), plus byte accounting covering context, uncompressed suffix and generated tokens (0.5-1 day).
  3. `ProtectedPress` in matched-budget and overhead variants, with strict sentinels and unit tests that every protected index survives and `n_kept` is exact (0.5-1 day).
  4. Shared-prefill multi-config runner: one full prefill, compute scores for every press, gather subsets, batch decodes across same-length configs (1-2 days; the biggest cost saver).
  5. KV restoration by index gather from the saved full cache, with matched-displacement and random-repair controls (0.5-1 day).
  6. Prefix-cached retention scorer for the A3 search, frozen before held-out evaluation (1-2 days).
  7. Fair-eviction port or second environment (1-2 days).
  8. Parity tests: the full-KV harness output must equal a plain HF forward; each press's indices must match the stock press on identical inputs; the compressed cache must equal a gather of the full cache, bit-exact under the same backend (1 day).
- **Main risks:**
  1. Qwen2.5 is not covered by kvpress CI.
  2. Attention-backend mismatch between main cells (SDPA/FA2), eager-only baselines, and AdaKV-style presses that forbid eager.
  3. Budget semantics: `compression_ratio` is the evicted fraction, windows and sinks are inside `n_kept`, masking presses don't save memory, and uneven per-layer budgets hit bug #298.
  4. Position handling when re-rotation is or isn't used.
  5. Version drift between kvpress 0.5.x and the Pitfalls 0.2.10 fork.
  6. Nondeterminism and top-k ties near the boundary, which matter because a single flipped action label changes Delta.
  7. Over-spending on idle GPUs.
- **Optional for the defense section.** Because SnapKV's scoring window is the part of the mechanism exposed to lower-trust content, a "trusted-window SnapKV" variant would be a cheap, mechanism-specific defense to compare against pinning. Options include scoring with a fixed trusted trailer or the generation prompt, or span-local windows as in Pitfalls.

### Gaps
- Effort estimates are my judgment, not sourced.
- I did not evaluate the HF leaderboard or Space for Qwen2.5-specific press quality, which would help choose the compression ratios worth screening.
