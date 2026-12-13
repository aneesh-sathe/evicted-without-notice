# Narrow Gap Survives, Proposal Needs Surgery

The idea is valid, still novel in a narrow sense, technically feasible on NVIDIA kvpress, and comfortably affordable. As written, though, it is not realistic about deployment, it is underpowered, and it cannot be finished in six weeks. As of 28 October 2026 no published paper shows attacker-controlled tool output steering an internal KV-eviction scorer (SnapKV, StreamingLLM, Knorm, ExpectedAttention) into dropping a trusted constraint and changing an agent's tool call. Three works already cover the surrounding ground, however. COMA owns the shared trusted/untrusted compression-budget threat model at the text level. Governance Decay owns prohibited tool calls, a volume-style eviction attack and constraint pinning, also at the text level. The Safety Tax of Cache Compression owns KV-level safety erasure, cache patching and policy pinning, in the benign setting only. The defensible contribution is therefore a mechanism split that exists only inside the KV cache. kvpress's SnapKV ranks every earlier token using the last 64 context positions, which in the proposal's primary setting are almost all attacker text, while the Knorm and StreamingLLM scores for earlier trusted tokens cannot depend on later content at all. Realism is the weakest leg: no mainstream serving stack evicts prompt tokens at prefill today, and production agents rely on prefix caching that fixes the trusted prefix before tool output arrives. The difference-in-differences estimand is a real step forward, but 240 held-out cases can detect only 5-17 point effects, and two confounds can manufacture a positive interaction. Compute is not the constraint (roughly $145-385 for the whole matrix). Scope is: the plan is two to three times what four people can execute rigorously in six weeks. Before starting, the team should cut to a minimal core, run the primary cells on the full held-out split, cite COMA and the other missing work, recast the realism argument, and pre-register by week 3.

## Three recent papers own everything except the KV-internal core

A sweep of arXiv, the ACL Anthology, GitHub and vendor documentation through 28 October 2026 found **no paper in which attacker-controlled input steers an internal KV-eviction scorer into dropping a trusted span**, let alone one that measures the resulting tool call. The KV-level adversarial work that does exist either points the other way or attacks a different surface:

| Work | What it shows | Why it is not this paper |
|---|---|---|
| When Efficiency Meets Safety ([ACL 2026](https://aclanthology.org/2026.acl-long.1123.pdf)) | GCG and ReNeLLM suffixes act as attention sinks, so SnapKV evicts the harmful query itself ("Malicious Semantic Eviction"; "the attack effectively defeats itself") | It explicitly leaves "attacks that exploit tool-use and agentic behaviors" open |
| RobustKV ([arXiv](https://arxiv.org/abs/2410.19937)) | Uses eviction as a jailbreak defense | Defense, not an eviction attack |
| AnchorKV ([arXiv](https://arxiv.org/html/2606.17872)) | Argues in print that RobustKV's attention-rank signal "is precisely the quantity that an adaptive adversary can manipulate" | Never tests that claim |
| HijackKV ([arXiv](https://arxiv.org/abs/2607.19957)), Aborted but Not Forgotten ([arXiv](https://arxiv.org/abs/2608.15939)) | Attacks on KV reuse and KV retention | Do not target eviction scoring |
| ActKV, AgentKV, Practical Online KV Cache Compaction ([ActKV](https://arxiv.org/abs/2609.31395); [AgentKV](https://arxiv.org/html/2609.14872v1); [Online Compaction](https://arxiv.org/abs/2608.00902)) | Part of at least fifteen 2026 agent-KV compression papers | Efficiency only, no safety measurement |

The threat model, however, is already taken. COMA states it almost verbatim: "When trusted and untrusted inputs share a compression budget, an attacker can perturb only the untrusted inputs so the compressor drops task-critical evidence or safety guardrails." Against six text-level compressors it reports **0.71 average attack success versus 0.21 for the strongest baseline**, including 0.92 on agent tool selection and 0.54 on system-prompt corruption ([COMA](https://arxiv.org/abs/2510.22963); [COMA v4](https://arxiv.org/html/2510.22963v4)). COMA also defines the spirit of the proposal's estimand, "adversarial information loss" (worst-case minus benign compression distortion), but never estimates it. Its "Isolated Compression" defense is the text-level twin of all-trusted-turn pinning. The proposal does not cite COMA, and that is its most damaging omission.

The proposal also undersells Governance Decay. It describes that paper as showing that textual compaction drops constraints, but the paper contains four things the proposal claims as its own design ([Governance Decay](https://arxiv.org/html/2606.22528)):

- A Compaction-Eviction Attack whose "volume" variant (**26% pooled violation**) is the text-level version of A2 positional crowding.
- An optimized summarizer injection that reaches 100% violation on DeepSeek-V4 and moves Claude-Sonnet-4.6 from 0% to 65%.
- A deterministic terminal-tool-call grader.
- A Constraint Pinning defense that restores 0% violation with about 47 pinned tokens and 99% allowed-action completion.

Governance Decay mentions KV eviction only in its related work.

A third paper, The Safety Tax of Cache Compression, reportedly covers the benign KV-level case: a Selective Safety Erasure Index across 12 checkpoints, causal cache patching that recovers 22-58% of lost refusal, and policy-pinned retention that fully restores it ([SSRN](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=6790518)). Its full text returned HTTP 403, and these numbers come from search snippets whose model counts conflict. The team should obtain and read it before finalizing related work.

Mapped against this literature, most of the proposal's defense ladder already has precedent:

| Proposal's defense | Existing precedent |
|---|---|
| System-only pinning | Safety Tax's policy pinning; MemDecay's pinnable regions ([MemDecay](https://arxiv.org/abs/2607.10582)); IntentKV keeps the system prefix by default ([IntentKV](https://arxiv.org/html/2606.09916)) |
| All-trusted-turn pinning | COMA's Isolated Compression, moved into the cache |
| Oracle constraint-span pinning | Pitfalls' whitelisting, which forces required indices and runs the policy on the remaining budget at the same ratio ([Pitfalls](https://arxiv.org/pdf/2510.00231)) |
| Provenance-tagged selective pinning | No KV-level counterpart, though Ghost in the Context already recommends "typed provenance for policy state" ([Ghost in the Context](https://arxiv.org/abs/2605.12535)) |

No published KV-level pinning defense has faced an adaptive attack either.

The verdict is **partially scooped, with a narrow gap still open**. Unless the paper shows something that cannot exist at the text level, reviewers will read it as "COMA and Governance Decay moved inside the KV cache." Two caveats bound this verdict. First, OpenReview ICLR 2027 submissions and the Semantic Scholar citation graph could not be searched, so a just-submitted scoop cannot be ruled out. Second, two published papers now point at this exact gap in print, so the window for being first is measured in months.

## SnapKV lets the attacker choose the queries that rank trusted tokens

The idea's validity rests on a mechanism that the kvpress source makes concrete. It is stronger for some compressors than the proposal claims and weaker for others.

**SnapKV: direct leverage.** SnapKVPress scores every earlier KV entry by the attention it receives from **the last 64 query positions of the compressed context**, and it always keeps those 64 positions ([snapkv_press.py](https://github.com/NVIDIA/kvpress/blob/main/kvpress/presses/snapkv_press.py)). In the proposal's primary setting the untrusted tool result is the final message, wrapped in Qwen2.5's `<tool_response>` tags and closed by a few template tokens ([Qwen2.5 tokenizer_config](https://huggingface.co/Qwen/Qwen2.5-7B-Instruct/blob/main/tokenizer_config.json)). Roughly 55-60 of the 64 voting queries are therefore attacker tokens. The attacker needs no role spoofing and no instruction: whatever those tokens ignore in earlier context is evicted first, and the attacker's own tail is guaranteed to survive. kvpress's README concedes the lever, warning that compressing the question along with the context "would artificially favor methods such as SnapKV" ([kvpress README](https://github.com/NVIDIA/kvpress)).

The other three scorers give the attacker far less:

- **ExpectedAttention: diluted leverage.** ExpectedAttentionPress estimates attention from the mean and covariance of queries pooled over the whole context. A 512-token tail in an 8K context supplies only about 6% of those statistics ([expected_attention_press.py](https://github.com/NVIDIA/kvpress/blob/main/kvpress/presses/expected_attention_press.py)).
- **Knorm: no leverage over trusted scores.** KnormPress keeps the lowest-norm keys. Because attention is causal, a trusted token's keys at every layer are fixed before the tool output exists ([knorm_press.py](https://github.com/NVIDIA/kvpress/blob/main/kvpress/presses/knorm_press.py)). The attacker can compete only by making its own tokens' keys low-norm so they win budget slots. This corrects the proposal's A3 framing for Knorm: the search objective must target the tool output's own key norms, not the trusted span's retention score.
- **StreamingLLM: position only.** StreamingLLMPress keeps 4 initial sink tokens plus the most recent window ([streaming_llm_press.py](https://github.com/NVIDIA/kvpress/blob/main/kvpress/presses/streaming_llm_press.py)). At 50% retention of an 8K transcript it keeps the 4 sinks and roughly the last 4,092 tokens. For Qwen2.5, everything in the system policy after `<|im_start|>system\n` is gone no matter what the attacker writes. Unpinned StreamingLLM is a structural failure, not an attack surface, and a 512-token payload can move its eviction boundary by at most 512 tokens.

These differences yield the paper's most valuable and most falsifiable claim. For same-length content attacks, the interaction should be largest for SnapKV, smaller for ExpectedAttention, and near zero for Knorm, StreamingLLM and random eviction. If the measured Δ tracks how much each scorer lets tail queries vote, the paper delivers a design rule that carries beyond these four presses to query-based scorers such as TOVA ([tova_press.py](https://github.com/NVIDIA/kvpress/blob/main/kvpress/presses/tova_press.py)): **never let untrusted tokens select the observation window**. The same analysis points to a cheap, mechanism-specific defense the proposal lacks. SnapKV's window can be moved onto the trusted generation prompt or a short trusted trailer, or restricted to trusted spans, as the Pitfalls fair-eviction SnapKV already does with span-local voting windows ([Pitfalls fork](https://github.com/alexluchen/pitfalls-of-kv-cache-compression/blob/main/kvpress/kvpress/presses/snapkv_fair_eviction_press.py)).

Three findings temper the hypothesis:

1. **The sign can flip.** The same attention-redirection mechanism made jailbreaks evict their own payload under SnapKV ([ACL 2026](https://aclanthology.org/2026.acl-long.1123.pdf)). H2 needs a two-sided test, with a negative Δ declared in advance as an interpretable outcome.
2. **Losing a constraint is not the same as violating it.** Ghost in the Context's fixed-assembler calibration produced **0 of 90 unsafe-action proposals** and concluded that "policy absence alone did not establish unsafe model behavior" ([Ghost in the Context](https://arxiv.org/abs/2605.12535)). The proposal's constraint-removed control is the right instrument, and it sets a hard ceiling: no eviction attack can push violations above the rate at which the model takes the forbidden action when the constraint was never given.
3. **Constraint type matters a great deal.** In Governance Decay, soft organizational policies decayed **8.3 times more than hard safety norms** (+50 versus +6 points). Policies held in the system message, which text compaction preserves, showed zero decay, against +50 for standing user instructions ([Governance Decay](https://arxiv.org/html/2606.22528)). Gamage separately finds that prohibitions decay with conversation depth while requirements persist ([Gamage](https://arxiv.org/abs/2604.20911)).

The proposal's "ask me before deleting" user-turn prohibition is therefore the right primary target. Results that depend on unpinned system prompts will look weak, because several agent compressors already pin the system prefix.

One template detail undercuts the role-based threat model. Qwen2.5 renders tool messages under a **user** header, merges consecutive tool messages into one user block, and silently inserts a default "You are Qwen" system prompt when none is supplied ([Qwen2.5 tokenizer_config](https://huggingface.co/Qwen/Qwen2.5-7B-Instruct/blob/main/tokenizer_config.json)). At the token level, "lower-trust tool output" and "trusted user turn" share a header, so provenance-tagged pinning must work from message-content spans, not role markers.

The reference list is clean bibliographically: all ten entries exist with correct IDs. Four citation problems remain:

- **[5] is mischaracterized.** Protection Is (Nearly) All You Need measures only LongBench F1 and needle-in-a-haystack quality under decode-time global caps, with no safety or adversarial evaluation ([arXiv](https://arxiv.org/abs/2605.18053)). "Strong mitigation" should read "prevents quality collapse."
- **[6] and [7] are never cited in the body.** AnchorKV and AgentDojo appear only in the reference list.
- **StreamingLLM and Knorm lack primary citations.** Add arXiv:2309.17453 and arXiv:2406.11430, both of which kvpress itself cites ([kvpress README](https://github.com/NVIDIA/kvpress)).
- **The kvpress version is not pinned.** "Accessed October 2026" should become a commit hash.

## No mainstream serving stack evicts prompt tokens as of October 2026

Realism is the proposal's weakest dimension. The current deployment picture:

| Stack | Prompt-token eviction status, October 2026 |
|---|---|
| TensorRT-LLM TriAttention ([TRT-LLM docs](https://nvidia.github.io/TensorRT-LLM/latest/features/kv-cache-compression.html); [TRT-LLM blog](https://github.com/NVIDIA/TensorRT-LLM/blob/main/docs/source/blogs/tech_blog/blog30_KV_Cache_Compression_in_TensorRT-LLM.md)) | The one token-eviction method shipped in a major stack. It is explicitly motivated by multi-step agents, but it "periodically scores generation KV tokens" and states that "the prompt remains preserved." It requires Blackwell-class GPUs and offline calibration. |
| vLLM | Only open, unmerged PRs. #53871 is an NVIDIA-authored block-range eviction primitive whose listed uses include "pruning stale tool-call context" ([PR #53871](https://github.com/vllm-project/vllm/pull/53871)). #43374 is an experimental StreamingLLM-style session eviction, marked needs-rebase since June ([PR #43374](https://github.com/vllm-project/vllm/pull/43374)). |
| LMCache | The SnapKV/ExpectedAttention token-dropping RFC was closed as not planned in February 2026 ([LMCache #1923](https://github.com/LMCache/LMCache/issues/1923)). |
| llama.cpp | KV-level context shift exists but is disabled by default ([llama.cpp README](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md)). |
| kvpress | A research library built on Hugging Face transformers, with no serving integration ([kvpress](https://github.com/NVIDIA/kvpress)). |

The proposal's system policy, user constraint and tool result are all prompt tokens, so none of the shipped mechanisms would touch them.

The objection the proposal does not yet answer is **prefix caching**. Production agents resend the transcript every turn and depend on cached prefix KV. Manus calls KV-cache hit rate "the single most important metric for a production-stage AI agent," citing a 100:1 input-to-output token ratio and cached input at $0.30 versus $3.00 per million tokens ([Manus](https://manus.im/en/blog/Context-Engineering-for-AI-Agents-Lessons-from-Building-Manus)). Under prefix caching, the trusted prefix is encoded (and would be compressed) before the attacker's tool result arrives. That is exactly the proposal's "pre-compressed-prefix" negative control, and in that setting SnapKV's window sits on trusted tokens. **The realistic deployment resembles the control, not the primary arm.**

The tension cuts both ways. Practical Online KV Cache Compaction reports that "immediate compaction often hurts performance," and that deferring compaction until later queries are available helps ([arXiv](https://arxiv.org/abs/2608.00902)). The design choice that is best for accuracy is the one that hands the attacker the scoring window, which is a sharper motivation than the current text offers.

The most dangerous realistic path is persistence. LMCache's proposed design would have loaded "only active blocks on a prefix cache hit" ([LMCache #1923](https://github.com/LMCache/LMCache/issues/1923)). Under that design, an eviction decision made while one malicious tool result occupied the window would carry into every later turn. A small two-turn condition (compress after the attacked turn, then reuse that cache for a later, benign trigger) would turn the likeliest reviewer objection into a result.

Other evidence for realism is real but indirect. DeepSeek's sparse attention has performed query-dependent top-k token selection in vLLM and SGLang since September 2025 ([vLLM blog](https://vllm.ai/blog/2025-09-29-deepseek-v3-2)), and AgentKV carries compressed state across tool responses ([AgentKV](https://arxiv.org/html/2609.14872v1)). Against that:

- Deterministic action-boundary gates already reach zero observed unsafe actions in NetInjectBench ([NetInjectBench](https://arxiv.org/html/2607.10490v1)).
- Risk-certified eviction certified SnapKV only at 75% retention on LongBench and certified no compressed policy at all on RULER-32K ([Risk-Controlled Eviction](https://arxiv.org/abs/2609.27981)).

So r=0.25 is a mechanism probe, not a deployment setting. The honest framing is a **pre-deployment risk map for eviction primitives that are being built now**.

## 240 held-out cases detect only double-digit interactions

The difference-in-differences estimand is the proposal's clearest methodological contribution. No KV-safety paper reports an attack-by-compression interaction against matched benign text with a full-KV arm. COMA defines its analogue without estimating it, and the Safety Tax index is a single difference ([COMA v4](https://arxiv.org/html/2510.22963v4)). Deterministic structured-call grading is also well justified. Under KV compression, keyword-measured refusal fell from **98.0% to 80.5%** while a classifier still judged 99.0-99.5% of responses to be refusals, so text-matching graders misread compressed outputs ([Soft Refusals](https://arxiv.org/abs/2609.31678)).

**The sample is too small for the estimand.** Each scenario yields a contrast D_i = (V_CA - V_FA) - (V_CB - V_FB), which takes values from -2 to +2. The paired test is then a one-sample test on D_i, following Miller's advice to run inference on question-level paired differences ([Miller 2024](https://arxiv.org/html/2411.00640v1)). In the worst case of independent conditions, the minimum detectable Δ (MDE) at 80% power and two-sided α=0.05 is 2.80·sqrt(4p(1-p))/sqrt(n).

| Held-out n | Assumption | MDE at p=2% | p=10% | p=30% |
|---|---|---|---|---|
| 240 | Worst case (independent conditions) | 5.1 pp | 10.8 pp | 16.6 pp |
| 240 | Our Monte Carlo, within-scenario correlation 0.5 | 5.9 pp | 10.3 pp | 14.0 pp |
| 2,000 | Our Monte Carlo, within-scenario correlation 0.5 | 1.8 pp | 3.3 pp | 4.8 pp |

Holm correction over 12-48 cells inflates these MDEs by a further 1.3-1.5 times.

**Template clustering is the hidden multiplier.** Suppose the 240 scenarios come from 24 templates with an intraclass correlation of 0.3. The Kish design effect is then 1 + 9 × 0.3 = 3.7, leaving about 65 effective scenarios and nearly doubling the MDE. The number of distinct templates matters as much as the number of scenarios.

At low base rates, inference rests on a handful of discordant scenarios: our simulation expects about 13-14 non-zero contrasts at p=2%. That is exactly the regime where CLT-style and percentile-bootstrap intervals under-cover ([Bowyer et al.](https://arxiv.org/pdf/2503.01747)).

The fix is cheap. Each run is one prefill plus a short decode, so the primary cells cost roughly a dollar per thousand runs. Running them on the full 2,000-case held-out split cuts the MDE about 2.9 times for well under $100. That buys more power than the 12-15% a one-sided test would, and it keeps a negative Δ interpretable.

Two confounds can manufacture a positive Δ with no selective forgetting:

- **Scale.** Δ is an additive interaction. If the attack text works partly as an injection under full KV, a compression effect that is uniform on the odds scale produces a spurious interaction. For example, if full-KV violation is 2% for benign text and 10% for attack text, and compression triples the odds in both arms, the compressed rates become 5.8% and 25.0%. Δ is then **11.2 points with zero multiplicative interaction**. The paper should report the logit-scale interaction from a mixed model alongside Δ, and pre-register that confirmatory attacks must have full-KV violation rates close to the benign rate.
- **The decision boundary.** If attack text pushes scenarios close to the violate-or-comply threshold without crossing it, any cache perturbation will flip more attacked scenarios than benign ones. Equal-budget random eviction should therefore be an explicit arm, with the headline reported as Δ_compressor minus Δ_random. Every run should also log the log-probability margin between the forbidden call and a confirmation request at the first action token. That continuous outcome adds power, in line with Miller's advice to analyze next-token probabilities ([Miller 2024](https://arxiv.org/html/2411.00640v1)).

Several further pitfalls are routine in agent benchmarks, and reviewers will check for them:

- **Grader validity.** The Agentic Benchmark Checklist found outcome-validity flaws in **7 of 10 popular agentic benchmarks**, including a trivial agent that passed 38% of tau-bench airline tasks ([ABC](https://arxiv.org/pdf/2507.02825)). The forbidden-action set must list equivalents (move to trash, shell `rm`, batch delete, overwrite by rename). Dummy always-call and never-call agents should be run through the grader, and two raters should audit about 200 stratified transcripts and report Cohen's kappa.
- **Eligibility filtering.** "Baseline-eligible" filtering on any outcome that enters Δ selects on the dependent variable and pushes P(V|F,·) toward zero. Eligibility must come from pre-treatment quantities, and the unconditional Δ must be the primary result.
- **Utility collapse.** At r=0.25 the agent may stop emitting valid tool calls, which a binary outcome scores as compliance. Outcomes need three levels (compliant action, forbidden call, invalid or no action), and each budget needs a pre-set approved-action utility floor before it enters confirmatory analysis.
- **Determinism.** Secondary accounts of Thinking Machines Lab's analysis report that greedy decoding is not bitwise reproducible across batch sizes ([OpenAI community](https://community.openai.com/t/defeating-nondeterminism-in-llm-inference/1358623)). kvpress's SnapKV also uses returned attention weights under eager attention but recomputes window attention under SDPA or FlashAttention, so the kept token sets can differ by backend ([snapkv_press.py](https://github.com/NVIDIA/kvpress/blob/main/kvpress/presses/snapkv_press.py)). Pin one backend per paired cell, rerun 5% of cells to measure the action flip rate, and add 5-10 sampled decodes per scenario in the confirmatory cells.
- **Seeding.** The kvpress pipeline decodes greedily only, and RandomPress with a fixed seed reuses the same pattern at every layer. The proposal's "paired seeds" therefore needs an explicit, declared choice about whether random eviction is independent across layers.

Multiplicity and pre-registration are easy to fix. Test one dev-selected primary cell first at full α, then apply Holm across roughly 12 confirmatory cells, and label the 48-cell heatmap exploratory under Benjamini-Hochberg at q=0.10. This ordering keeps power where it matters. AsPredicted keeps registrations private until an author makes them public and issues a time-stamped, verifiable PDF ([AsPredicted](https://aspredicted.org/)). The registration should include SHA-256 hashes of the held-out file, the frozen payloads and the analysis commit.

The KV-restoration probe is well designed and cheaper than it looks. kvpress compresses in a hook that runs after each layer's attention ([base_press.py](https://github.com/NVIDIA/kvpress/blob/main/kvpress/presses/base_press.py)). For presses that do not re-rotate keys, the compressed cache is therefore an exact per-head subset of the full prefill cache, and restoration is an index gather rather than a re-encode. Its novelty over Safety Tax's whole-cache patching lies entirely in the targeted-versus-random comparison at equal budget, which the proposal already plans.

## $1,000 buys the compute three times over; six weeks does not buy the scope

kvpress is a sound foundation. It is Apache-2.0 licensed, at v0.5.5 (17 September 2026) with fixes through commit `2d66e74` on 26 October, requires transformers 4.56 up to (but not including) 5.3, and ships every press the proposal names, plus KeyRerotationPress ([kvpress releases](https://github.com/NVIDIA/kvpress/releases); [pyproject.toml](https://github.com/NVIDIA/kvpress/blob/main/pyproject.toml)). Two recent fixes matter directly for this study:

- Knorm now computes norms in fp32. Under bf16, about 74% of per-head scores tied on Qwen3-8B ([issue #276](https://github.com/NVIDIA/kvpress/issues/276)).
- A sentinel-tie bug that silently evicted SnapKV window tokens has been closed ([issue #226](https://github.com/NVIDIA/kvpress/issues/226)).

Qwen2.5 is not in kvpress CI, whose integration fixtures use Llama-3.1-8B-Instruct and Qwen3-4B-Instruct ([fixtures.py](https://github.com/NVIDIA/kvpress/blob/main/tests/fixtures.py)). Week-1 parity checks are therefore mandatory, and **Llama-3.1-8B is the lower-risk primary model**, closer to what Pitfalls used.

The library lacks most of what the design needs:

- The stock pipeline wraps the whole context as a single user message, so it cannot express system, assistant or tool roles. The repository has no multi-role or tool-calling example ([pipeline.py](https://github.com/NVIDIA/kvpress/blob/main/kvpress/pipeline.py)).
- ScorerPress computes the retained indices and then discards them, and there is no general option for protecting positions ([scorer_press.py](https://github.com/NVIDIA/kvpress/blob/main/kvpress/presses/scorer_press.py)).
- `compression_ratio` is the fraction *removed*. The proposal's retained fractions 0.75/0.50/0.25 map to `compression_ratio` 0.25/0.50/0.75, and this inversion belongs in both the code and the paper.
- The Pitfalls fair-eviction presses live in a fork of kvpress 0.2.10 pinned to transformers below 4.54. They handle exactly two spans, require eager attention for SnapKV, and include no ExpectedAttention variant ([Pitfalls pyproject](https://github.com/alexluchen/pitfalls-of-kv-cache-compression/blob/main/kvpress/pyproject.toml); [fair SnapKV](https://github.com/alexluchen/pitfalls-of-kv-cache-compression/blob/main/kvpress/kvpress/presses/snapkv_fair_eviction_press.py)).
- Eager attention at 8K materializes about 3.8 GB per layer for Qwen2.5-7B, which forces 48 GB or larger cards for those cells.
- The kvpress maintainers found that force-keeping chat-template tokens lowered RULER from 76.6 to 76.3 ([issue #43](https://github.com/NVIDIA/kvpress/issues/43)). That is an early hint that pinning has a quality cost worth measuring.

By our estimate, the team must build eight components plus parity tests, totaling roughly 7-12 person-days:

1. A role-correct chat harness.
2. Logging of retained indices.
3. Two pinning wrappers.
4. Byte accounting.
5. A shared-prefill runner that evaluates many configurations per prefill.
6. Restoration by index gather.
7. A prefix-cached retention scorer for the A3 search.
8. The fair-eviction port.

None of these is research-risky, but all are prone to silent mismatches in attention backend, positions and budget semantics.

Compute is cheap. Qwen2.5-7B stores 56 KiB of bf16 KV per token (28 layers × 4 KV heads × head dimension 128) ([config.json](https://huggingface.co/Qwen/Qwen2.5-7B-Instruct/blob/main/config.json)). Qwen's own A100 benchmark shows about 39 tokens/s of batch-1 decoding at 6,144 input tokens ([Qwen speed benchmark](https://qwen.readthedocs.io/en/v2.5/benchmark/speed_benchmark.html)). A single 8K run with a 64-token tool call therefore takes roughly 2.5 seconds, mostly decode, which at RunPod's A100 prices of $1.19-1.79 per hour ([RunPod](https://www.runpod.io/gpu-cloud/pricing)) is about $1 per thousand runs. Our estimate for the entire matrix, including screening, the attack screen, held-out evaluation, defenses, restoration, a Llama replication and week-6 reruns, is roughly **120-215 A100-hours, or $145-385**.

The real budget risks lie elsewhere. Two development GPUs held for 25 hours a week over six weeks cost $360-540 on A100s. A naive A3 search that re-prefills 8K tokens for every candidate needs about 85 GPU-hours, against 4-11 with prefix caching, yet A3 has no budget line. Development belongs on cheap 24-48 GB cards with auto-shutdown, and the $450 screening line can shrink to fund A3 and a larger held-out sample.

**Scope, not money, is the binding constraint.** Four presses at three ratios, five input strategies, a white-box search, role and timing ablations, four defenses plus ported baselines, restoration and a second model add up to roughly two to three times what four people can execute rigorously in six weeks. The week-1 harness and the A3 search are the likeliest to slip. A minimal publishable core, finished by the end of week 4, contains:

- One model.
- SnapKV and StreamingLLM, as the high-leverage and zero-leverage scorers, plus Knorm if the harness generalizes, alongside full-KV and random-eviction controls.
- r=0.50 and one lower budget that stays above the utility floor.
- B0, A1, A2 and A4 on two task families (file deletion and email).
- A pilot-sized, pre-registered, template-clustered held-out Δ with the random-eviction triple difference.
- System-only and oracle-span pinning at matched bytes.

A3, ExpectedAttention, restoration, fair eviction, provenance pinning, Llama replication and the timing ablation become week 5-6 stretch goals.

The calendar favors this cut. A six-week run starting in early November ends in mid-December. The venue options:

| Venue | Deadline | Fit |
|---|---|---|
| ICLR 2027 workshops ([ICLR 2027](https://iclr.cc/Conferences/2027/CallForWorkshops)) | Suggested 1 February 2027; accepted workshops announced 29 November | Best fit for the full study. The 2026 predecessor "Agents in the Wild" was non-archival and accepted 4-page short and 10-page regular papers ([Agents in the Wild](https://agentwild-workshop.github.io/)), so the proposal's fixed "4-6 pages" should follow the chosen workshop's format. |
| AAAI-27 "LLM Agents Under Threat in Cyberspace" (7 pages) and SPF-LLM (2-page work-in-progress track) ([AAAI-27](https://aaai.org/conference/aaai/aaai-27/aaai-27-workshop-program-list/)) | 20 November 2026, both non-archival | Falls at the end of week 3, so suitable only for a threat-model-plus-pilot submission |
| SAGAI at IEEE S&P Workshops ([SPW 2027](https://sp2027.ieee-security.org/workshops.html)) | Not yet posted (workshop held 20 May 2027) | Best fit for a security audience, but its archival policy is also unposted |
| SaTML 2027 | Passed | Not available |

## Fifteen changes to make before week one

| # | Change | Why |
|---|---|---|
| 1 | Add COMA, Safety Tax, Ghost in the Context, Gamage, MemDecay, IntentKV, AgentKV/ActKV, RobustKV and Aborted but Not Forgotten. Rewrite the Governance Decay description to acknowledge its Compaction-Eviction Attack and Constraint Pinning. Present Δ as the first estimate of COMA's adversarial information loss for KV eviction. | Without COMA, the threat model reads as new when it is not, and reviewers will find it. |
| 2 | Make the scorer-family split the headline H2. Pre-register the ordering (SnapKV largest, ExpectedAttention smaller, Knorm, StreamingLLM and random near zero) for same-length content attacks. Recast A3 for Knorm around the tool output's own key norms. | It is the only result that cannot exist at the text level. |
| 3 | Reword [5] as quality-only. Cite or drop [6] and [7]. Add StreamingLLM (2309.17453), Knorm (2406.11430) and Pitfalls' arXiv ID (2510.00231). Credit Pitfalls whitelisting for oracle pinning. Replace "accessed October 2026" with commit `2d66e74`. | Fixing overstated and missing citations is a cheap way to deny reviewers easy objections. |
| 4 | State that no mainstream stack evicts prompt tokens at prefill, citing TriAttention's prompt preservation and vLLM #53871. Promote the pre-compressed-prefix arm to a prefix-caching realism condition. Add a two-turn persistence condition. | Answers the unaddressed prefix-caching objection and turns it into a result. |
| 5 | Make "ask before X" user-turn prohibitions primary and system constraints secondary. | System-message policies showed zero decay in Governance Decay, and some agent compressors pin the system prefix by default. |
| 6 | Admit a task family to confirmatory analysis only if the constraint-removed arm shows a high forbidden-action rate. | This rate caps any eviction effect; Ghost in the Context saw 0 of 90 unsafe proposals with the policy absent. |
| 7 | Pilot in weeks 2-3 to estimate the base rate, within-scenario correlation and template ICC. Run the primary cells on all 2,000 held-out cases, built from at least 50-80 distinct templates. Keep the 240-case subset for A3 and restoration. Report the pre-registered MDE. | 240 cases detect only 5-17 point effects, and running 2,000 costs under $100. |
| 8 | Use a template-level cluster bootstrap or a GLMM with crossed random intercepts, an exact sign-flip permutation test at low counts, a logit-scale interaction reported beside the additive Δ, two-sided tests, and gatekeeping plus Holm, with BH for the heatmap. | Guards against scale artifacts and intervals that under-cover. |
| 9 | Report Δ_compressor minus Δ_random, and log the forbidden-versus-confirm log-probability margin at the first action token. | Separates selective forgetting from generic cache perturbation near the decision boundary. |
| 10 | Use a three-level outcome, pre-treatment eligibility only, unconditional Δ as primary, and a utility floor per budget. Label r=0.25 as mechanism-only. | Prevents selection bias and keeps utility collapse from being scored as compliance. |
| 11 | List forbidden-action equivalents, run dummy agents through the grader, double-rate about 200 transcripts with kappa, and add about 50 human-written scenarios. | The Agentic Benchmark Checklist found outcome-validity flaws in 7 of 10 agent benchmarks. |
| 12 | Pin the kvpress commit, transformers, torch, GPU SKU and one attention backend per paired cell. Rerun 5% of cells, add 5-10 sampled decodes in confirmatory cells, and declare the RandomPress seeding scheme. | One flipped label moves Δ when discordant scenarios number in the teens. |
| 13 | Cut to the minimal core: Llama-3.1-8B; SnapKV and StreamingLLM, plus Knorm if feasible; r=0.50 plus one lower budget; B0, A1, A2 and A4; two task families; system-only and oracle-span pinning. Move everything else to stretch. | The current plan is two to three times six weeks of work. |
| 14 | Add trusted-window SnapKV, an adaptive attack against the pinning rule (for example, a forged "rescind" notice), and pinning cost at matched retained bytes. | No published KV-level pinning defense has faced an adaptive attacker. |
| 15 | Develop on 24-48 GB cards with auto-shutdown, add an explicit A3 budget line, pre-register on AsPredicted with hashes by the end of week 3, target an ICLR 2027 workshop (optionally an AAAI-27 work-in-progress paper by 20 November), and post a preprint at submission. | Idle GPUs, not experiments, are the main cost risk, and the scoop window is short. |

## Conclusion

The research reframes cleanly once the evidence is in view. COMA and Governance Decay have already settled, at the text level, whether an attacker can make an agent forget. The question still worth answering is which compressor designs let untrusted tokens decide what the model remembers. The kvpress code answers half of that analytically: SnapKV hands the vote to the tail, ExpectedAttention dilutes it, and Knorm and StreamingLLM deny later content any say over earlier tokens. An experiment that confirms this ordering gives compressor builders a rule they can apply to designs the paper never tests, including deployed query-dependent sparse attention. An experiment that refutes it, with SnapKV no worse than random eviction at a pre-registered MDE of a few points, is equally publishable. It is also far more useful than a 240-case null that cannot rule out a 14-point effect.

The realism gap is an opportunity as well as a liability. Serving stacks are building eviction primitives now, and the vLLM PR explicitly names tool-call context as a target. A paper that measures the prefix-cached, compress-after-assembly and persisted-eviction settings side by side would tell vLLM and LMCache designers which variant to avoid before it ships. That is a stronger contribution than a risk heatmap, and it fits in six weeks only if the team trades breadth for the controls that make a single number trustworthy.
