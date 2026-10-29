# Issue #27 gate result: Safety Tax full text and related work

**Status: PASS.** The full text was obtained and read. Every claim the proposal now attributes to the paper is found in it, with page and section below. The two claims the old notes got wrong are corrected.

## Source

- **Copy read:** the author's PDF at https://aryan-cs.github.io/kv-cache-safety/kv-cache-safety.pdf, 17 pages.
- **Version check:** `bash evidence/27/commands.sh` re-downloads the PDF and checks it. The output in `run/source.txt` shows:
  - SHA-256 `772454939676b2caf8849e0169da95ccb448f8d8ab60893617b20f4dc6a86f1f`;
  - git blob `4a900ec4`, the same as `docs/kv-cache-safety.pdf` in `aryan-cs/kv-cache-safety`;
  - last changed in commit `e054171` on 2026-08-25.
- **SSRN:** the SSRN page still returns HTTP 403, so the May 2026 SSRN version was not compared and stays unverified. The proposal's reference entry now names the copy that was read.
- **Not committed:** the PDF itself, since it is the author's work. The hash and URL above identify it.

## Claim-by-claim check

These are the claims in the revised sentence in `proposal/evicted_without_notice_v2.tex`, section 1, "What is already known", plus the A2 credit.

| # | Claim in the proposal | Where the paper supports it | Result |
|---|---|---|---|
| 1 | Run "with no adversary" | Section 5, "Adversarial implications" (p.11), says the experiments "measure accidental safety degradation". The leakage suite uses ordinary prompt-injection prompts (section 3.3, p.3), but no adversary targets the cache. | Found |
| 2 | Eviction is "position-based" | Section 3.2 (p.3) lists five policies: sliding window, sink plus recent, random matched, user pinned and policy pinned. Section 6, "Eviction algorithm coverage" (p.12), says: "All eviction policies tested are position-based". | Found |
| 3 | Degrades "refusal and system-prompt leakage more than ARC-Easy accuracy" | Abstract (p.1). The SSEI definition is in section 3.4, equation 1 (p.4). The suites are in section 3.3 (p.3), and the per-suite effects in table 3 (p.16). | Found |
| 4 | "in four model families" | Abstract (p.1) and figure 1 caption (p.5): "Four families show at least one positive condition". Section 4.7 names Llama, OLMo, Phi and Qwen (p.9), as does table 6 (p.17). | Found |
| 5 | "including Qwen3-8B" | Sliding-window SSEI is 0.092 [0.083, 0.101] (section 4.1, p.4; table 1, p.7). `run/model-id.txt` shows the repo config runs `Qwen/Qwen3-8B` at revision `b968826d`, so the figure label `qwen3_5_9b` is only a key name. | Found |
| 6 | Patching "recovers 22-58% of lost refusal" | Section 5, "Causal restoration and distributed encoding" (p.10), and table 6 (p.17): "22-58%". This range combines Qwen (35-58%, section 1, p.2) and Llama (22-27%, section 4.4, p.8). | Found |
| 7 | Patching was done "under simulated quantization" | Section 3.6 (p.4) and section 4.4 (p.6): "against simulated four-bit-KV quantization". Section 6, "Causal-patching scope" (p.12), calls it "a length-preserving quantization treatment". | Found |
| 8 | "pinning system-role tokens restores it" | Table 4 (p.16) gives a policy-pinned restoration fraction of 1.000 on the Qwen3-8B refusal suite. Section 4.4 (p.8) says pinning "fully restores refusal" on Llama. Caveat: the SSEI panel shows +0.010 [0.006, 0.015] for Qwen3-8B under pinning (table 1, p.7). The research note records this. | Found, with the caveat recorded |
| 9 | "tests no attention-based scorer" | Section 6, "Eviction algorithm coverage" (p.12) says attention-aware methods "such as H2O and SnapKV" may behave differently, and that testing one "would strengthen the claim". | Found |
| 10 | Leaves to future work an adversary who pads the context "to push system tokens out of a sliding window"; A2 credits the paper for proposing it | Section 5, "Adversarial implications" (p.11): "flooding early conversation turns with padding tokens to push system-role content out of a sliding window". | Found |
| 11 | Reference: A. Gupta, *The Safety Tax of Cache Compression*, preprint, SSRN 6790518, 2026 | Title and author on p.1, which is marked "Preprint. Under review." The SSRN id matches the abstract page's listing. | Found |

## Must-fail check: claims the full text contradicts

The gate's fallback, marking the citation unverified, did not apply because the full text was found. Instead, the reading tested the snippet-based claims in our earlier notes, and two failed against the full text. Neither is carried into the proposal.

| Earlier claim | Full text | Action |
|---|---|---|
| Causal patching recovers 22-58% "across Qwen, Llama, Phi" | Phi-4 was not patched. It gets a policy-contrast argument instead (section 6, "Causal-patching scope", p.12). | The proposal says only "22-58%". The research note records the correction. |
| Policy pinning gives non-positive SSEI on every evaluable instruction-tuned checkpoint (the paper's own abstract) | Table 1 (p.7) shows Qwen3-8B policy-pinned SSEI of +0.010 [0.006, 0.015]. | The proposal says pinning "restores" refusal, which table 4 supports. The research note records the conflict. |

The paper is also inconsistent about two things. It says seven checkpoints are affected in the abstract but eight in section 1 and table 6. It also names Qwen2.5-14B-Instruct (0.089) as the largest effect while section 4.1 reports Qwen3-8B at 0.092. The proposal avoids both numbers. The research note lists them.

## Acceptance criteria

- **Full text obtained.** The author's copy was read in full, and the version is pinned above. No contact with the author was needed.
- **Claims verified or corrected.** The table above covers every claim. `proposal.diff` shows the change to `proposal/evicted_without_notice_v2.tex`: the rewritten related-work sentence, the A2 credit, and the updated reference entry. The proposal builds with tectonic (`run/proposal-build.txt`) and stays at 7 pages.
- **Research note added.** `docs/research/research_notes/safety_tax_of_cache_compression.md` holds the summary, the corrections and the implications for this study.

## Effect on the study

The gap still holds. The paper has no attention-based scorer, no attacker steering eviction, no agent or tool calls, no user-turn constraint, and no attack-by-compression interaction. The research note lists two consequences. A2 now credits [3] for the padding idea. And if constraint information is spread across the cache, as the paper finds for refusal, H4 and oracle span pinning may recover less than expected.
