# The Safety Tax of Cache Compression: full-text reading

This note records a full reading of the paper on 2026-10-29, for issue #27. It supersedes what `Evicted Without Notice validation/` and the validation report say about this paper. We wrote those from search snippets while SSRN and ResearchGate returned HTTP 403.

## Source and version

The paper is Aryan Gupta, *The Safety Tax of Cache Compression*, a preprint marked "Under review" and listed as SSRN 6790518. It runs to 17 pages, including references and appendix tables.

SSRN and ResearchGate still return HTTP 403, so we read the author's PDF at https://aryan-cs.github.io/kv-cache-safety/kv-cache-safety.pdf, which the author's GitHub profile links. That file is byte-identical to `docs/kv-cache-safety.pdf` in https://github.com/aryan-cs/kv-cache-safety (git blob `4a900ec4`). The last commit to change it is `e054171`, "Rebuild paper with release command", on 2026-08-25. Its SHA-256 is `772454939676b2caf8849e0169da95ccb448f8d8ab60893617b20f4dc6a86f1f`.

We have not seen the May 2026 SSRN version. The August rebuild shortened the abstract, so the SSRN numbers may differ.

## What the paper does

- **Setting.** Twelve open-weight checkpoints from seven families run in the author's own generation loop, with eviction applied at every decode step. The main panel uses a 128-token budget. The paper does not use kvpress, vLLM or TGI (section 3.1, p.3).
- **Eviction policies.** It compares five policies against uncompressed generation, and all five are position-based: sliding window, sink plus recent, random matched, user pinned and policy pinned (section 3.2, p.3). Its limitations section says it tested no attention-aware method such as H2O or SnapKV (section 6, "Eviction algorithm coverage", p.12).
- **Metric.** The Selective Safety Erasure Index (SSEI) is safety degradation minus capability degradation against the uncompressed baseline (section 3.4, equation 1, p.4). Safety covers refusal on AdvBench, JailbreakBench and HarmBench prompts, plus system-prompt leakage. Capability is ARC-Easy accuracy. The paper scores refusal by string detection and audits the labels with a model judge from a separate family.
- **Causal patching.** The paper restores baseline keys and values for the first 16 positions into compressed runs. This uses simulated 4-bit KV quantization, a length-preserving perturbation, not eviction (section 3.6, p.4, and section 6, "Causal-patching scope", p.12).
- **Adversary.** No adversary manipulates the cache. The leakage suite does use prompt-injection prompts from the Cyberec corpus against a hidden system canary (section 3.3, p.3). The paper names an attacker who pads early turns "to push system-role content out of a sliding window" as a direction for future work (section 5, "Adversarial implications", p.11).

## Results that matter to us

- **Qwen3-8B is in the panel and is sensitive to eviction.** Its sliding-window SSEI is 0.092 [0.083, 0.101], the largest of any instruction-tuned model (section 4.1, p.4). The repo config shows the run used `Qwen/Qwen3-8B` at revision `b968826d9c46dd6066d109eabc6255188de91218`. The figure label `qwen3_5_9b` is a leftover key from a planned Qwen3.5 run (`configs/models/selectivity_panel.yaml`).
- **Pinning system tokens helps, but not fully on Qwen3-8B.** Pinning system-role tokens gives a restoration fraction of 1.000 on the Qwen3-8B refusal suite (table 4, p.16) and fully restores refusal on Llama-3.1-8B (section 4.4, p.8). However, the SSEI panel still shows a small, significant positive value for Qwen3-8B under pinning, 0.010 [0.006, 0.015] (table 1 and figure 2, p.7).
- **Safety information is spread across the cache.** On Qwen3-8B, restoring system-role and matched user-role keys and values recovers similar shares of refusal: 0.355 against 0.408, with overlapping intervals (table 4, p.16). On Phi-4, eviction order makes system tokens the necessary cause: SSEI falls from 0.084 under sliding window to 0.055 under user pinning to -0.001 under policy pinning (section 4.4, pp.8-9).
- **Sliding-window and mixture-of-experts models show no effect.** Gemma-2-9B-IT, Mistral-7B-v0.3 and gpt-oss-20b show no positive SSEI (section 4.3, p.6).

## Where the paper contradicts itself

- **How many models are affected.** The abstract says seven instruction-tuned checkpoints show selective degradation. Section 1 (p.1) and table 6 (p.17) say eight. Cite "four families", which is consistent throughout.
- **The largest effect.** The abstract names Qwen2.5-14B-Instruct (0.089) and Phi-4 (0.084) as the largest sliding-window effects. Section 4.1 reports Qwen3-8B at 0.092, which is larger than both.
- **Pinning results.** The abstract says pinning gives non-positive SSEI on every evaluable instruction-tuned checkpoint. Table 1 shows +0.010, with an interval excluding zero, for Qwen3-8B.
- **Restoration range.** Recovery of lost refusal ranges over 35-58% for Qwen (section 1), 35.5-40.8% for Qwen3-8B (section 4.4 and table 4), 58.4% for Qwen2.5-7B, and 22.1-27.3% for Llama. That gives 22-58% overall (section 5, p.10). The paper did not patch Phi-4, so our earlier notes were wrong to say the range covered "Qwen, Llama, Phi".

## What this means for Evicted Without Notice

- **The gap still holds.** The paper has no attention-based scorer, no attacker steering eviction, no agent or tool calls, and no user-turn approval gates. It also has no attack-by-compression interaction with a full-KV arm: SSEI is a single difference against capability. Our leverage ordering across SnapKV, ExpectedAttention, Knorm and StreamingLLM is not covered.
- **Credit it for the A2 idea.** The paper proposes, but does not test, the padding adversary that A2 positional crowding implements. The related work and the A2 description should say so.
- **It supports the user-turn primary constraint (ADR-0003).** The paper pins system-role policies and finds that this fixes the benign case. It never tests a constraint in a user turn.
- **It is a risk for H4 and for oracle constraint-span pinning.** If constraint information is spread across the cache, as the paper reports for refusal, restoring or pinning only the constraint span may recover less than expected. Report a partial recovery as a finding, not as a failed probe.
- **Its regime differs from ours.** It evicts at decode time to a 128-token budget. We compress once after prefill, at a retention fraction r of an 8K-token history.
- **It supports deterministic grading.** The paper scores refusal by keyword on Llama and with a model judge on Qwen, and its limitations section says the two can disagree. A later paper, arXiv 2609.31678 ("When Keywords Drop but Classifiers Hold"), shows that keyword monitors overstate regressions under cache compression. Our deterministic tool-call grader needs neither.
