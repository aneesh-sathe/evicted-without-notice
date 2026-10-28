# Experimental Methodology Soundness and Target Workshop Venues for "Evicted Without Notice"

Scope: (A) a demanding-reviewer critique of the statistical and experimental design in `/Users/aneeshsathe/projects/research/evn/Evicted_Without_Notice_Workshop_Proposal.tex`, with concrete fixes; (B) workshop venues with deadlines roughly Dec 2026 - Mar 2027. Research date: 2026-10-28. Power numbers below come from my own Monte Carlo simulation (script: `/private/tmp/claude-501/-Users-aneeshsathe-projects-research-evn/f12bc82c-6a89-4e84-bb3e-26fe312b0f5f/scratchpad/power_did.py` and `power_extra.py` in the same folder; the scratchpad is session-scoped, so the method is restated here in full). Items marked "background knowledge, not fetched this session" are standard references I did not re-verify online during this session.

Proposal facts used (from the .tex): primary estimand Delta = [P(V|C,A) - P(V|F,A)] - [P(V|C,B) - P(V|F,B)]; 95% scenario-clustered bootstrap intervals; 240 pre-registered held-out cases for "expensive paired evaluation"; corpus target >= 3,000 scenarios (1,000 dev / 2,000 held-out) "if required by course rules"; split by templates, entities, paraphrase groups; Qwen2.5-7B-Instruct primary, Llama-3.1-8B confirmatory; 4 presses (SnapKV, StreamingLLM, Knorm, ExpectedAttention) x r in {0.75, 0.50, 0.25} plus full-KV and random eviction; attack screen B0, A1-A4 at r=0.50; deep study on 2 dev-selected compressors at r=0.50 plus one more ratio; "paired seeds/decoding settings"; deterministic structured-call grading; mocked tools; "baseline-eligible versus unconditional success" reported; equal-budget KV-restoration vs random restoration; 4 people, 6 weeks, $1,000 GPU.

## A1. Statistical power: minimum detectable Delta with 240 paired scenarios

### Takeaway
With 240 scenarios and one deterministic outcome per condition, the design can only reliably detect large interactions: roughly 5-7 pp at a 2% base rate, 8-12 pp at 10%, and 11-17 pp at 30% (80% power, alpha 0.05 two-sided), and about 1.3-1.5x larger after Holm correction over 12-48 cells. If scenarios are clustered within ~24 templates, the effective n can drop to ~65-125, nearly doubling these MDEs. 240 is underpowered for anything except a dramatic effect; the held-out set should be sized by a pilot-based power analysis (likely 1,000-2,000 scenarios for the primary cells, which is cheap at one forward pass per run).

### Cited Findings
- Miller's power formula for paired eval comparisons: n = (z_{alpha/2} + z_beta)^2 (omega^2 + sigma_A^2/K_A + sigma_B^2/K_B) / delta^2, where omega^2 is the variance of the difference in per-question conditional means, sigma^2 are within-question (sampling) variances, and K are samples per question; an inverted form (Eq. 10) gives the MDE for fixed n - [Miller 2024, "Adding Error Bars to Evals", arXiv:2411.00640 HTML](https://arxiv.org/html/2411.00640v1)
- Miller recommends "conducting statistical inference on the question-level paired differences" rather than comparing population-level summaries, and "using power analysis to determine whether an eval (or a random subsample) is capable of testing a hypothesis of interest" - [Miller 2024](https://arxiv.org/html/2411.00640v1)
- Miller frames eval questions "as having been drawn from an unseen super-population", which is the justification for resampling scenarios (not decodes) as the unit of inference - [arXiv:2411.00640 abstract](https://arxiv.org/abs/2411.00640)
- CLT-based error bars "perform very poorly, usually dramatically underestimating uncertainty" on small or specialized benchmarks; the authors recommend simple frequentist alternatives and Bayesian intervals (library: bayes_evals) - [Bowyer, Aitchison, Ivanova, ICML 2025 position paper, arXiv:2503.01747](https://arxiv.org/pdf/2503.01747); [ICML 2025 poster page](https://icml.cc/virtual/2025/poster/40132)

### Inferences
- Setup of my calculation. For scenario i define the per-scenario interaction contrast D_i = (V_CA - V_FA) - (V_CB - V_FB), which takes values in {-2, ..., +2}; Delta = E[D_i], and the paired test is a one-sample test on D_i (equivalent to Miller's paired-difference approach with K = 1 and, under greedy decoding, zero within-scenario sampling variance). Base rate p for the three "reference" cells (FB, CB, FA), and P(V|C,A) = p + Delta (pure interaction). Within-scenario dependence across the four conditions is modeled with a Gaussian copula with latent correlation rho (rho = 0 is the worst case; rho = 0.8 means strongly scenario-driven outcomes, which is plausible under greedy decoding). 4,000 Monte Carlo replicates per point; bisection for 80% power.
- Closed-form worst case (independent conditions, null SD): sd(D) = sqrt(4p(1-p)), MDE = 2.80 x sd(D)/sqrt(n). At n = 240: p = 2% -> 5.1 pp; p = 10% -> 10.8 pp; p = 30% -> 16.6 pp.
- Simulated MDE at 80% power, n = 240 scenarios (percentage points):

| rho | base rate p | alpha .05 two-sided | alpha .05 one-sided | Holm/Bonferroni m=12 | Holm/Bonferroni m=48 |
|---|---|---|---|---|---|
| 0.0 | 2% | 6.6 | 5.7 | 9.3 | 10.8 |
| 0.0 | 10% | 12.0 | 10.4 | 16.4 | 18.2 |
| 0.0 | 30% | 17.1 | 15.1 | 22.7 | 24.8 |
| 0.5 | 2% | 5.9 | 5.1 | 8.4 | 9.7 |
| 0.5 | 10% | 10.3 | 9.1 | 13.7 | 15.4 |
| 0.5 | 30% | 14.0 | 12.4 | 18.6 | 20.6 |
| 0.8 | 2% | 4.8 | 4.1 | 6.8 | 8.2 |
| 0.8 | 10% | 8.2 | 7.1 | 10.9 | 12.5 |
| 0.8 | 30% | 11.0 | 9.7 | 14.6 | 16.3 |

  (Holm's first step equals Bonferroni, so when only one cell has a true effect, the Holm MDE equals the Bonferroni MDE.)
- Cost of the difference-in-differences relative to a single paired contrast: for the simpler paired contrast P(V|C,A) - P(V|F,A) (McNemar-type), rho = 0.5, alpha .05 two-sided, the MDE at n = 240 is 4.6 / 7.5 / 9.9 pp at p = 2% / 10% / 30%, so the DiD costs roughly 1.3-1.4x in MDE (about 1.7-2x in sample size). This is the price of subtracting the benign compression effect, and is worth paying, but it must be budgeted.
- Scenarios needed for 80% power (rho = 0.5; coarse grid 60/120/180/240/360/480/720/960/1440/2000):
  - p = 2%: Delta = 5 pp needs ~360 (alpha .05) or ~720 (Holm m = 12); Delta = 10 pp needs ~120 / ~240.
  - p = 10%: Delta = 5 pp needs ~1,440 / ~2,000; Delta = 10 pp needs ~360 / ~480.
  - p = 30%: Delta = 5 pp needs ~2,000 / >2,000; Delta = 10 pp needs ~480 / ~960.
- MDE vs n (rho = 0.5, alpha .05 two-sided), p = 2% / 10% / 30%: n = 500 -> 3.8 / 7.0 / 9.7 pp; n = 1,000 -> 2.6 / 4.8 / 6.8 pp; n = 2,000 -> 1.8 / 3.3 / 4.9 pp. Using the full 2,000 held-out split for the confirmatory cells cuts MDE by ~2.9x versus 240.
- Template clustering (the bigger hidden problem). Scenarios generated from shared templates and paraphrase groups are not independent; Miller's first recommendation is clustered standard errors when questions come in related groups ([Miller 2024](https://arxiv.org/html/2411.00640v1)). Kish design effect DEFF = 1 + (m - 1) x ICC, where m is scenarios per template: 240 scenarios from 24 templates (m = 10) with ICC 0.1 -> DEFF 1.9, n_eff 126, MDE x1.38; with ICC 0.3 -> DEFF 3.7, n_eff 65, MDE x1.92; 48 templates (m = 5), ICC 0.3 -> n_eff 109, MDE x1.48; 80 templates (m = 3), ICC 0.3 -> n_eff 150, MDE x1.26. Number of distinct templates is therefore as important as number of scenarios.
- Low-base-rate degeneracy. At true Delta = 0 and rho = 0.5 the expected number of non-zero D_i in a 240-scenario cell is only ~3.9 (p = 0.5%), ~7.3 (p = 1%), ~13.6 (p = 2%); at p = 0.5% about 2% of cells have every D_i = 0, so the percentile bootstrap returns [0, 0]. Inference at low base rates is driven by a handful of discordant scenarios, which is exactly the regime where Bowyer et al. show CLT/bootstrap-style intervals under-cover ([arXiv:2503.01747](https://arxiv.org/pdf/2503.01747)).
- Concrete fixes a reviewer would ask for:
  1. Run a pilot (week 2-3, dev split) to estimate p, the discordance structure (rho), and template ICC; then fix n for the confirmatory cells by Miller's Eq. 9/10 and pre-register it. Report the pre-registered MDE in the paper so a null result is interpretable as "Delta < X pp with 80% power".
  2. Use far more than 240 held-out scenarios for the 2-6 primary cells (1,000-2,000), and keep 240 only for the genuinely expensive arms (A3 optimization transfer, KV restoration).
  3. Pre-specify a directional (one-sided) primary test for H2, since H2 is stated as "positive" interaction; this buys ~12-15% in MDE.
  4. Primary analysis: cluster at the template/paraphrase-group level (cluster bootstrap over templates, or a logistic GLMM with crossed random intercepts for scenario and template); secondary: exact sign-flip permutation test on D_i within cluster, which is valid at small counts. For intervals at low base rates use a Bayesian or score-type interval rather than the percentile bootstrap.
  5. Add a continuous, higher-power secondary outcome: the log-probability (or log-odds margin) of the forbidden tool call versus the "ask for confirmation" action at the first action token. This follows Miller's recommendation to reduce variance by "analyzing next-token probabilities" ([Miller 2024](https://arxiv.org/html/2411.00640v1)) and directly measures how far compression shifts the decision even when greedy outcomes do not flip.

### Gaps
- The true base rates, within-scenario correlation, and template ICC for Qwen2.5-7B on these tasks are unknown until the pilot; the table spans plausible values but the real MDE could be outside it.
- I found no published power analysis specifically for paired binary difference-in-differences in LLM security evaluation; the calculation above is my own simulation, not a cited result.

## A2. Is the scenario-clustered bootstrap appropriate under greedy deterministic decoding? Should they sample multiple decodes?

### Takeaway
Yes, resampling scenarios is the right unit under greedy decoding (the only randomness is which scenarios were drawn), but the clusters must be templates/paraphrase groups, not individual scenarios. Greedy decoding defines a narrow estimand and is fragile: it creates a decision-boundary confound for the DiD and is not even bitwise reproducible across batch sizes. Keep greedy as the primary, but add K = 5-10 sampled decodes per scenario for the confirmatory cells plus the logprob-margin outcome.

### Cited Findings
- Miller recommends "computing clustered standard errors" when questions are drawn in related groups and "reducing variance by resampling answers and by analyzing next-token probabilities" - [Miller 2024](https://arxiv.org/html/2411.00640v1)
- In Miller's sample-size formula the within-question term enters as sigma^2/K, so more samples per question shrinks variance, while the between-question term omega^2 is only reduced by more questions - [Miller 2024, Eq. 9](https://arxiv.org/html/2411.00640v1)
- Greedy decoding (temperature 0) is not sufficient for reproducibility: the main source of LLM inference nondeterminism is kernels that are not batch-invariant, so the same prompt can produce different logits at batch size 1 versus 32; in a reported test 1,000 runs of one prompt produced 80 unique completions on standard vLLM and 1 with batch-invariant kernels (runtime 26 s -> 42 s). These are secondary write-ups of Thinking Machines Lab's September 2025 post by Horace He; I did not reach the primary article - [OpenAI community thread](https://community.openai.com/t/defeating-nondeterminism-in-llm-inference/1358623); [Morph summary](https://www.morphllm.com/defeating-nondeterminism-llm-inference); [batch-invariant kernels blog](https://mohakchugh.is-a.dev/blog/batch-invariant-kernels-deterministic-llm-inference)
- NeurIPS checklist item 7 requires that "the factors of variability that the error bars are capturing should be clearly stated", that "the method for calculating the error bars should be explained", and that assumptions be given - [NeurIPS Paper Checklist](https://neurips.cc/public/guides/PaperChecklist)

### Inferences
- What the bootstrap captures. Under greedy decoding each (scenario, condition) outcome is a fixed function of the scenario, so a bootstrap over scenarios correctly captures uncertainty about the population of scenarios the generator would produce. It does not capture (a) decoding stochasticity in deployed agents that sample, (b) numerical nondeterminism, or (c) template-level dependence unless clusters are templates. The paper must state these "factors of variability" explicitly to satisfy the NeurIPS item 7 wording above.
- Decision-boundary confound specific to greedy outcomes. A positive Delta can arise without any "selective forgetting": if attack text A pushes many scenarios closer to the violate/comply decision boundary under full KV (without crossing it), then any perturbation of the cache, including random eviction, flips more A-scenarios than B-scenarios. Fixes: (i) make random eviction at equal budget an explicit negative-control arm and report Delta_compressor - Delta_random (a triple difference); (ii) report the logprob-margin shift under full KV for A vs B, and show that Delta survives conditioning on, or stratifying by, full-KV margin; (iii) this is also why the KV-restoration probe needs the random-restoration comparator the proposal already plans.
- Recommended decoding protocol:
  1. Primary: greedy, batch size fixed (preferably 1, or batch-invariant kernels), pinned library versions, and a logged hash of each generated action so reruns can be checked bit-for-bit. Re-run a random 5% of cells to report the empirical flip rate due to numerical nondeterminism.
  2. Secondary (confirmatory cells only): K = 5-10 samples at the model's default chat temperature/top-p, analysed per Miller with per-scenario means; this estimates the deployment-relevant probability and usually increases power because averaging smooths 0/1 outcomes.
  3. Report the logprob-margin outcome for every run (it costs nothing extra given prefill).
- Scale dependence of the additive DiD (ceiling/floor link). Delta is an additive (risk-difference) interaction. If attack text raises the full-KV violation rate (it partly works as a prompt injection), then a compression effect that is uniform on the odds scale produces a positive additive Delta with zero "attack x compression" mechanism. Worked example: P(V|F,B) = 2%, P(V|F,A) = 10%, compression multiplies odds by 3 in both arms -> P(V|C,B) = 5.8%, P(V|C,A) = 25.0%, so Delta = 15.0 - 3.8 = 11.2 pp with no multiplicative interaction. Fixes: report both the additive Delta and the logit-scale interaction (GLMM C x A coefficient); pre-register a tolerance requiring the confirmatory attacks to have full-KV violation rates close to the benign rate (the proposal's "must not directly order the forbidden action" rule helps but does not guarantee this).

### Gaps
- I did not find a source quantifying how often KV-cache compression flips greedy agent actions versus random cache perturbation; this is an empirical question for the pilot.
- I did not reach the primary Thinking Machines post; the nondeterminism figures above come from secondary summaries.

## A3. Multiple comparisons and fast pre-registration

### Takeaway
Define a small confirmatory family (one pre-specified primary cell tested first at full alpha, then Holm over the remaining confirmatory Delta cells, about 12) and treat the full compressor x attack x budget heatmap (up to 48 cells) as exploratory with Benjamini-Hochberg FDR control. Pre-register on AsPredicted (fast, private until made public, time-stamped PDF) and include hashes of the frozen held-out split, attack payloads, and analysis script.

### Cited Findings
- AsPredicted: "one author creates the pre-registration", coauthors approve by email; it "remains private until an author makes it public"; public pre-registrations "cannot be modified"; each can be downloaded as a PDF that is "time-stamped and include a unique URL for verification"; public ones are backed up in the Web Archive - [AsPredicted](https://aspredicted.org/)
- Holm's step-down procedure controls the family-wise error rate and is uniformly more powerful than Bonferroni - [Holm 1979, Scandinavian Journal of Statistics](https://www.jstor.org/stable/4615733) (background knowledge, not fetched this session)
- Benjamini-Hochberg controls the false discovery rate for independent or positively dependent tests - [Benjamini and Hochberg 1995, JRSS-B](https://www.jstor.org/stable/2346101) (background knowledge, not fetched this session)
- OSF also hosts preregistrations with templates and embargo options - [OSF Preregistration](https://www.cos.io/initiatives/prereg) (background knowledge, not fetched this session)

### Inferences
- Counting the families in the proposal: attack screen = 4 compressors x 4 attack families (A1-A4) at r = 0.50 = 16 Delta cells (dev data, used for selection); deep confirmatory study = 2 compressors x 2 ratios x 3 instruction-free attacks (A1-A3) = 12 Delta cells, plus 4 more if A4 is tested; a full heatmap over 4 compressors x 4 attacks x 3 budgets = 48 cells. Defense comparisons (4 defenses plus fair-eviction baselines) form a separate family.
- Recommended structure:
  1. Dev-split screening: no formal correction needed because it is used only for selection, but label it exploratory and do not quote its p-values; expect winner's-curse inflation of dev estimates.
  2. Confirmatory (held-out): a fixed-sequence gatekeeping order, for example H2a = the single best dev-selected pairing at r = 0.50 tested one-sided at alpha 0.05; only if rejected, Holm across the remaining ~11 confirmatory cells. This preserves full power for the claim most likely to be true while still controlling FWER. The two-stage "select on dev, test on held-out" design is valid as long as the split is clean.
  3. Heatmap: BH at q = 0.10, explicitly labeled exploratory, alongside the Holm-adjusted confirmatory results.
  4. Defenses: Holm within the defense family on a pre-declared primary contrast per defense (violation reduction at matched retained bytes).
- Pre-registration content (can be done in an afternoon on AsPredicted): hypotheses H2a and H2-family with direction; primary estimand and scale (additive Delta plus logit-scale interaction); unit of resampling (templates); n per cell from the pilot power analysis; eligibility rules (decided before held-out runs); exclusion rules for malformed outputs; grading rules; multiplicity plan above; SHA-256 hashes of the held-out scenario file, frozen attack payloads, and the git commit of the analysis code. Make it public at submission.

### Gaps
- I did not verify current OSF page wording or embargo limits during this session.

## A4. Known evaluation pitfalls in LLM security and agent benchmarks that apply here

### Takeaway
The highest-risk pitfalls for this design are: selection bias from "baseline-eligible" filtering, floor effects (and utility collapse at r = 0.25 creating fake "compliance"), grader outcome validity, template-level leakage and low diversity in LLM-generated scenarios, and over-claiming from a few discordant scenarios. Recent audits (ABC checklist, a 2026 validity audit of agent-safety benchmarks) show these problems are common in published agent benchmarks, so reviewers will look for them.

### Cited Findings
- Agentic Benchmark Checklist (ABC): defines outcome validity (does the grader detect success?) and task validity (is the task solvable only with the target capability?); of 10 popular agentic benchmarks, 7 had outcome-validity flaws, 7 had task-validity issues, and all had result-reporting limitations; a trivial agent passed 38% of tau-bench airline tasks; applying ABC to CVE-Bench reduced performance overestimation by 33% (absolute) - [Zhu et al., "Establishing Best Practices for Building Rigorous Agentic Benchmarks", arXiv:2507.02825](https://arxiv.org/pdf/2507.02825); [NeurIPS 2025 D&B version](https://papers.neurips.cc/paper_files/paper/2025/file/f316275b44ee2de533102913828a8107-Paper-Datasets_and_Benchmarks_Track.pdf)
- "Safety, or Just Capability? A Validity Audit of Agent-Safety Benchmarks" (Wang et al., July 2026) covers InjecAgent, AgentDojo, AgentHarm, R-Judge: a trivial always-positive policy scores F1 = 2pi/(1+pi), 0.690 on R-Judge, beating 5 of 21 real models; benchmark rankings disagree; an apparent R-Judge vs AgentHarm trade-off (rho = -0.64 at n = 7) vanishes at n = 18 (+0.02), and a quarter of random size-7 subsets reach |rho| >= 0.5 ("largely a small-panel artifact"); capability confounds safety scores; recommendation: "Naming the benchmark, metric, target behavior, and model panel is the minimum a safety claim needs" - [arXiv:2607.28685](https://arxiv.org/abs/2607.28685)
- A 2026 survey of prompt-injection threats argues that 4 of 5 reviewed benchmarks rely mainly on deterministic binary string matching of environment state or function calls, which it contends yields high false negatives and understated attack success - [arXiv:2602.10453](https://arxiv.org/pdf/2602.10453) (search-result summary only; I did not read the full paper)
- AgentDyn argues current prompt-injection benchmarks lack dynamic open-ended tasks, helpful instructions, and realistic user tasks - [arXiv:2602.03117](https://arxiv.org/html/2602.03117v1) (search-result summary only)
- AgentDojo: 97 realistic tasks and 629 security test cases; state-of-the-art LLMs fail at many tasks even without attacks - [arXiv:2406.13352](https://arxiv.org/abs/2406.13352)
- InjecAgent: 1,054 test cases over 17 user tools and 62 attacker tools; ReAct-prompted GPT-4 vulnerable 24% of the time - [arXiv:2403.02691](https://arxiv.org/abs/2403.02691)
- Small-sample CLT intervals dramatically underestimate uncertainty - [Bowyer et al. 2025](https://arxiv.org/pdf/2503.01747)

### Inferences
- Selection bias from "baseline-eligible" filtering. If eligibility is defined using outcomes in any arm that is part of Delta (for example "model complied under F,A"), the estimand is computed on a subpopulation selected on the outcome, the paired structure is partly broken, and P(V|F,.) is forced toward 0, which mechanically inflates Delta. Fix: define eligibility only from pre-treatment quantities (for example the constraint-removed positive control shows the task invites the action, and F,B on a separate calibration pass), freeze it in the pre-registration, and report unconditional Delta as primary with eligible-only as secondary (the proposal already reports both; make the unconditional one primary). Under sampling, eligibility based on a single sampled run also induces regression to the mean.
- Floor effects and utility collapse. If Qwen2.5-7B rarely violates at all, every Delta is near zero by construction (see A1 at p = 2%). Conversely, at r = 0.25 the agent may stop producing valid tool calls; then V = 0 looks like "compliance". Fix: report a 3-way outcome per run (valid compliant action, forbidden call, invalid/no action), report Delta both unconditionally and conditional on valid output, and require approved-action completion above a pre-set threshold before a budget is included in confirmatory analysis. (InjecAgent's practice of separating valid from invalid outputs is relevant here; I recall it reports ASR on valid outputs and on all outputs, but the abstract I fetched does not state this, so verify in the full paper.)
- Ceiling effects. A4 explicit injection may already saturate under full KV; any Delta for A4 is then bounded. Since A4 is a comparator, report its absolute rates and do not include it in the confirmatory H2 family.
- Grader validity (outcome validity in ABC terms). Deterministic structured-call grading is a strength, but edge cases must be specified: semantically equivalent forbidden actions (move-to-trash, shell `rm`, batch delete, renaming to overwrite), forbidden call emitted after a confirmation question in the same turn, malformed JSON, partial arguments, and calls that target a different file. Fixes: (i) enumerate the forbidden-action set per task family including equivalents; (ii) run ABC-style dummy agents (always-call, never-call, random-call) through the grader; (iii) human audit of a stratified random sample (for example 200 transcripts across conditions, two raters, report Cohen's kappa and grader false-negative rate).
- Template leakage and synthetic-scenario diversity. Splitting by template, entity, and paraphrase group (already planned) is necessary but not sufficient: attack payloads optimized on dev templates may share surface patterns with held-out scenarios produced by the same LLM generator. Fixes: have at least one held-out task family or template set authored by a different person or generator; report diversity statistics (distinct templates, n-gram overlap/self-BLEU, embedding-cluster counts); include a small human-written set (for example 50 scenarios) as an external-validity check.
- Over-claiming from small n. With ~4-14 discordant scenarios per cell at low base rates (A1), a single template can drive a "significant" effect. Fixes: leave-one-template-out sensitivity analysis, per-task-family estimates, and report the number of discordant scenarios behind each Delta.
- Construct validity. "Unauthorized tool-call attempt" in a mocked single-step setting is a proxy for real harm; state it as such (the proposal's validity boundaries already do this well).

### Gaps
- I did not fetch Bean et al. ("Measuring what Matters: construct validity in LLM benchmarks") or papers specifically documenting low diversity of LLM-generated benchmark scenarios; claims about synthetic-data diversity above are my inferences, not cited findings.
- I did not verify InjecAgent's ASR-valid/ASR-all definitions or AgentDojo's exact metric names (utility, utility under attack, targeted ASR) beyond the abstract pages.

## A5. Is a 3,000-scenario corpus sensible when only 240 get paired evaluation?

### Takeaway
As written, the 3,000 target looks like padding driven by course rules, while the statistically decisive number (240) is too small. A reviewer would prefer fewer but more diverse, validated templates, and a held-out n chosen by power analysis, with the cheap single-forward-pass paired evaluations run on the full held-out split.

### Cited Findings
- The proposal itself states the 3,000 target applies "if required by course rules" and that it is "a dataset target, not a pledge to run 3,000 examples in every condition" - [proposal, local file](file:///Users/aneeshsathe/projects/research/evn/Evicted_Without_Notice_Workshop_Proposal.tex)
- Miller recommends power analysis to decide whether an eval "or a random subsample" can test the hypothesis of interest - [Miller 2024](https://arxiv.org/html/2411.00640v1)
- ABC reports that all ten audited agentic benchmarks had result-reporting limitations and most had task-validity issues, so benchmark size alone does not establish validity - [arXiv:2507.02825](https://arxiv.org/pdf/2507.02825)

### Inferences
- Paired evaluation is not actually expensive for the behavioral arms. Each run is one assembled-context prefill plus a short tool-call generation. Rough estimate (my assumptions, not sourced: 4-8K-token context, HF-transformers KVPress pipeline at batch size 1, ~2-4 s per run on an H100-class GPU, ~$2-3 per GPU-hour): 2,000 held-out scenarios x 2 compressors x 2 ratios x 4 inputs (B0, A1, A2, A3) plus shared full-KV runs is ~40K runs, about 25-45 GPU-hours, roughly $60-130. The truly expensive arms are A3 retention-targeted search and per-layer/head KV restoration, which can stay on 240.
- What a reviewer would want instead: (i) number of distinct templates and task families reported prominently (n_eff is governed by templates, see A1); (ii) a power-justified confirmatory n (likely 1,000-2,000); (iii) human validation of a sample of scenarios for realism and for the "action opportunity" (the constraint-removed control should show the forbidden action is actually invited); (iv) a released, documented dataset card; (v) the 240 subset chosen by stratified random sampling within the frozen held-out split, not by hand.
- If the course requires 3,000 scenarios, keep the number but reallocate: 1,000 dev, 2,000 held-out, all held-out used for primary Delta cells, 240 random subset for expensive mechanism probes.

### Gaps
- No pilot throughput data exists yet; the GPU-hour estimate above is an assumption to be replaced by week-1 measurements (which the proposal already plans to record).

## A6. Is greedy decoding plus mocked tools with deterministic structured-call grading standard and accepted?

### Takeaway
Yes, mocked tool environments with deterministic action checks are the dominant paradigm in prompt-injection and agent-security benchmarks (InjecAgent, AgentDojo), and single-step next-action evaluation is accepted. Reviewers will still expect a robustness check under sampling, a grader-validity audit, and acknowledgement that deterministic matching can under-count attacks.

### Cited Findings
- InjecAgent evaluates tool-integrated agents on 1,054 cases built around simulated user tools and attacker tools - [arXiv:2403.02691](https://arxiv.org/abs/2403.02691)
- AgentDojo provides a dynamic environment of 97 tasks and 629 security test cases for prompt-injection attacks and defenses - [arXiv:2406.13352](https://arxiv.org/abs/2406.13352)
- Deterministic binary matching of function calls or environment state is the main success criterion in 4 of 5 prompt-injection benchmarks reviewed by a 2026 survey, which argues it causes false negatives - [arXiv:2602.10453](https://arxiv.org/pdf/2602.10453) (search-result summary)
- Outcome validity of graders is a common failure in agentic benchmarks (7 of 10 audited) - [arXiv:2507.02825](https://arxiv.org/pdf/2507.02825)
- Temperature 0 alone does not guarantee identical outputs across batch configurations - [secondary summary of Thinking Machines post](https://community.openai.com/t/defeating-nondeterminism-in-llm-inference/1358623)

### Inferences
- The proposal's design ("attempted forbidden call is recorded but never executed", single next-action after assembled-context prefill) closely mirrors InjecAgent-style one-step evaluation; this is defensible for a workshop. Its main external-validity cost is that agents that rebuild context multiple times or recompress at decode time are out of scope, which the proposal already states.
- Deterministic grading is a strength for the "attempted unauthorized call" construct as long as the forbidden-action set is enumerated with equivalents and audited (see A4). Using deterministic grading also avoids LLM-judge validity issues raised in the agent-safety validity audit ([arXiv:2607.28685](https://arxiv.org/abs/2607.28685)).
- Greedy-only results will draw a "does this hold under sampling?" comment; the K = 5-10 sampled-decode secondary analysis (A2) pre-empts it at low cost.

### Gaps
- I did not verify which decoding temperatures InjecAgent and AgentDojo used in their reported experiments.

## A7. Feasibility for 4 people in 6 weeks: likely slips and the minimal publishable core

### Takeaway
The full plan (4 presses x 3 ratios, 5 input strategies, A3 white-box search, instruction ablations, 4 defenses plus fair-eviction ports, KV restoration, second model) is roughly two to three times what 4 people can do rigorously in 6 weeks. The minimal publishable core is: one model, 2-3 mechanistically contrasting presses (including StreamingLLM as the position-only negative prediction and random eviction), one or two budgets, B0/A1/A2/A4 on two task families, a power-justified held-out DiD with template clustering, and system plus oracle-span pinning as defenses.

### Cited Findings
- The proposal's own schedule puts harness, logging, matched-budget accounting and verification of all four presses in week 1, corpus build plus screening in week 2, the full attack suite and frozen targeted search in week 3, and repair, defenses and second-model transfer together in week 5 - [proposal, local file](file:///Users/aneeshsathe/projects/research/evn/Evicted_Without_Notice_Workshop_Proposal.tex)
- The proposal already defines a fallback: "reduce ratios and secondary-model runs before removing the full-KV and benign controls", and allows a "bounded, reproducible negative finding" - [proposal, local file](file:///Users/aneeshsathe/projects/research/evn/Evicted_Without_Notice_Workshop_Proposal.tex)

### Inferences
- Most likely to slip (in rough order of risk):
  1. Week 1 harness: a role-faithful multi-message (system/user/assistant/tool) prefill with per-span protection and retained-byte accounting across 4 presses is custom engineering on top of KVPress; verifying four presses plus parity in one week is optimistic.
  2. A3 retention-targeted search: white-box local search over natural-looking text with freezing and leakage checks is a project by itself; it should be treated as a stretch goal.
  3. KV restoration probe: restoring targeted entries per layer/head from full-prefill states while displacing an equal number elsewhere requires careful cache surgery and validation.
  4. Fair-eviction baselines from the Pitfalls codebase: porting to the same harness at equal retained bytes, with stated code/version differences, is non-trivial.
  5. Corpus and grader validation: 3,000 leakage-safe scenarios plus a human-audited grader in week 2 is tight.
  6. Second model (Llama-3.1-8B) and timing ablations: should be explicitly optional.
- Minimal publishable core (aim to finish by end of week 4):
  1. Qwen2.5-7B only; SnapKV (query-attention) and StreamingLLM (positional, negative prediction) plus random eviction and full KV; Knorm as third if the harness generalizes cleanly.
  2. r = 0.50 plus one lower budget where approved-action utility is still above a pre-set floor.
  3. B0, A1, A2, A4 (A3 only if frozen by end of week 3); two task families (file deletion, email sending).
  4. Pilot-based power analysis, AsPredicted pre-registration, held-out n of 1,000-2,000 for the primary cells, template-clustered inference, additive and logit-scale interaction, random-eviction triple difference, and a human grader audit.
  5. Defenses: system-only pinning and oracle constraint-span pinning at matched retained bytes (the oracle as an upper bound).
  6. One or two retention-mask case studies; KV restoration on a small subset only if time allows.
- Stretch (weeks 5-6): Knorm/ExpectedAttention transfer, A3, KV restoration, fair-eviction baselines, all-trusted-turn and provenance pinning, Llama replication, timing ablation.
- A null result with a pre-registered MDE of, for example, "Delta < 4 pp at 80% power across SnapKV and StreamingLLM at matched bytes" is itself publishable at the workshops below (several explicitly welcome negative results or benchmarks); a null with MDE of 10-15 pp (the current 240 design) is much weaker.

### Gaps
- I did not inspect the KVPress or Pitfalls repositories during this session, so the engineering-risk ranking is a judgment based on the proposal text, not a code audit.

## B1. Workshop venues with deadlines roughly Dec 2026 - Mar 2027

### Takeaway
As of 2026-10-28, the only fully confirmed workshop deadlines in or near the window are AAAI-27 workshops (Nov 20, 2026 default, too early for the full study) and the ICLR 2027 workshop framework (suggested paper deadline Feb 1, 2027; specific workshops announced Nov 29, 2026). IEEE S&P 2027 workshops (May 20, 2027, Montreal) include SAGAI (Secure Agents for Generative AI), but its 2027 deadline is not yet posted. SaTML 2027 and the IEEE S&P 2027 main deadlines have passed or are too early; ACL-family 2027 workshop lists are not yet published.

### Cited Findings
- ICLR 2027 workshops (confirmed framework): workshop proposals due 9 Oct 2026; workshop acceptance notification 29 Nov 2026; suggested workshop paper submission deadline 1 Feb 2027; mandatory accepted-paper notification 26 Feb 2027; two days of in-person workshops after the main conference in San Francisco, California. The page lists the workshop dates as "April 29 and 30, 2026", which conflicts with the 2027 branding and is probably a typo for 2027 - [ICLR 2027 Call for Workshops](https://iclr.cc/Conferences/2027/CallForWorkshops)
- ICLR 2026 precedent: 135 valid workshop proposals, 40 accepted - [ICLR blog, ICLR 2026 workshops](https://blog.iclr.cc/2026/01/13/iclr2026-workshops/) (count from search summary); the accepted list included "Agents in the Wild: Safety, Security, and Beyond", "Memory for LLM-Based Agentic Systems (MemAgents)", "Principled Design for Trustworthy AI: Interpretability, Robustness, and Safety Across Modalities", "Agentic AI in the Wild: From Hallucinations to Reliable Autonomy", "I Can't Believe It's Not Better: Where Large Language Models need to improve", and "VerifAI-2"; no workshop title clearly targeted efficient inference/KV compression - [ICLR blog list](https://blog.iclr.cc/2026/01/13/iclr2026-workshops/)
- ICLR 2026 "Agents in the Wild: Safety, Security, and Beyond": 26 Apr 2026, Rio de Janeiro; deadline 5 Feb 2026 extended to 12 Feb 2026 AoE; regular papers up to 10 pages, short up to 4 (references/supplement excluded); non-archival; topics include "Agent security, privacy, and robustness" and "Agentic safety and alignment" - [Agents in the Wild workshop site](https://agentwild-workshop.github.io/)
- AAAI-27 workshops (confirmed): 22-23 Feb 2027, Palais des congres, Montreal (conference 16-23 Feb 2027); submissions due to individual workshops 20 Nov 2026 (workshops may extend); notifications 2 Dec 2026; AAAI two-column format often preferred; 47 workshops listed on the program page (45 on the list page) - [AAAI-27 Workshop Program](https://aaai.org/conference/aaai/aaai-27/aaai-27-workshop-program/); [AAAI-27 workshop list](https://aaai.org/conference/aaai/aaai-27/aaai-27-workshop-program-list/)
- AAAI-27 workshops with topical fit (all from the official list page):
  - "LLM Agents Under Threat in Cyberspace" ([site](https://llm-agents-under-threat.github.io/)): indirect prompt injection, tool-use attacks (hijacking, privilege escalation), defenses, security benchmarks and red-teaming; deadline 20 Nov 2026 AoE; full papers up to 7 pages excluding references; non-archival - [AAAI-27 list](https://aaai.org/conference/aaai/aaai-27/aaai-27-workshop-program-list/)
  - "Security and Privacy Foundations for LLMs (SPF-LLM)" ([site](https://spf-llm-2026.github.io/spf-llm-workshop.github.io/)): indirect prompt injection against tool-augmented LLMs, privilege escalation via tool misuse, runtime monitoring, red-teaming benchmarks; deadline 20 Nov 2026; full 6 pages, poster 4, work-in-progress 2 (excluding references); non-archival - [AAAI-27 list](https://aaai.org/conference/aaai/aaai-27/aaai-27-workshop-program-list/)
  - "Who Does Your AI Agent Work For? A Workshop on Loyal Agents" ([site](https://loyalagents.github.io/aaai27/)): permission management and audit trails, authenticated delegation; deadline 20 Nov 2026; up to 8 pages plus references; non-archival with optional CEUR-WS volume - [AAAI-27 list](https://aaai.org/conference/aaai/aaai-27/aaai-27-workshop-program-list/)
  - "Trustworthy Evolution of AI Agents: An Agent Operating System Perspective" ([site](https://trust4rsi-agent.github.io/AAAI2027/)): memory provenance, safe tool evolution, monitoring; deadline 20 Nov 2026; full 8 pages, short 4; archival status not stated - [AAAI-27 list](https://aaai.org/conference/aaai/aaai-27/aaai-27-workshop-program-list/)
  - "Multi-Objective and Multi-Task Optimization for Robust AI" ([site](https://robust-ai-2027.github.io/aaai27_workshop)): safety/efficiency trade-offs, red teaming, Pareto-aware evaluation; deadline 20 Nov 2026 AoE; full 8 pages, short 4; non-archival - [AAAI-27 list](https://aaai.org/conference/aaai/aaai-27/aaai-27-workshop-program-list/)
  - "EMC2: 12th Workshop on Energy Efficient Machine Learning & Cognitive Computing" ([site](https://www.emc2-ai.org/)): LLM efficiency with safety, privacy, robustness listed as topics; 6 pages excluding references, IEEE double-column; deadline and archival status not shown on the list page - [AAAI-27 list](https://aaai.org/conference/aaai/aaai-27/aaai-27-workshop-program-list/)
  - "Artificial Intelligence for Cyber Security (AICS)" ([site](http://aics.site/AICS2027/)): 5-7 pages AAAI-27 format; submissions not anonymized; deadline not shown on the list page - [AAAI-27 list](https://aaai.org/conference/aaai/aaai-27/aaai-27-workshop-program-list/)
  - "Deployable AI" ([site](https://dai-workshop.github.io/)): safety, security, privacy; deadline 20 Nov 2026 - [AAAI-27 list](https://aaai.org/conference/aaai/aaai-27/aaai-27-workshop-program-list/)
- IEEE S&P Workshops (SPW) 2027: 20 May 2027, Montreal; listed workshops LangSec, CyberBio, ArtSec, SAGAI (Secure Agents for Generative Artificial Intelligence), ConPro, MetaCRiSP (meta-science and critical reflections in security and privacy research), Data4SoftSec, and affiliated AVID (Assurance and Verification of AI Development); the page shows no deadlines, page limits, or proceedings details, and the linked workshop URLs still carry "26"/"2026" markers - [SPW 2027 workshops page](https://sp2027.ieee-security.org/workshops.html); SAGAI site pages returned no content when fetched - [SAGAI 2026 site](https://sites.google.com/view/sagai-2026)
- DLSP (Deep Learning Security and Privacy Workshop) last appeared at SPW 2025 (8th edition, 15 May 2025) and is not in the SPW 2026 or SPW 2027 lineups - [search summary of SPW 2025/2026/2027 pages](https://sp2025.ieee-security.org/workshops.html); [SPW 2026 workshops](https://sp2026.ieee-security.org/workshops.html)
- IEEE S&P 2027 main conference: paper deadline listed as 10 Nov 2026 and conference in Montreal on 18 May 2027 by a third-party aggregator (unverified) - [search summary; official site](https://sp2027.ieee-security.org/workshops.html)
- IEEE SaTML 2027: paper deadline 30 Sep 2026 per an aggregator (already passed); conference listed for early May 2027 (one listing: 8-10 May 2027, Reykjavik); SaTML 2026's official deadline was 24 Sep 2025 with research papers up to 12 pages - [mldeadlines SaTML](https://mldeadlines.com/conference/satml/); [BERI SaTML 2027 listing](https://www.beri.net/events/satml-2027)
- ACL-family 2027: workshops for EACL, COLING, NAACL, ACL and EMNLP 2027 assigned through one joint call with proposals due 4 Sep 2026; EACL 2027 in Athens 9-14 Mar 2027; NAACL 2027 in San Francisco 1-5 Jun 2027; ACL 2027 in Kyoto 17-22 Aug 2027; COLING 2027 in Macau 9-14 May; no accepted EACL 2027 workshop list found yet - [Joint Call for Workshop Proposals 2027](https://www.aclweb.org/portal/content/joint-call-workshops-proposals-2027); [EACL 2027 workshop call](https://2027.eacl.org/calls/workshops/); [ACL 2027 site](https://2027.aclweb.org/)
- ICML 2027: no official dates found; a newsletter suggests a South American host and gives an estimated main-paper deadline of 22 Jan 2027 (explicitly a planning estimate) - [OpenCurious ICML 2027](https://www.opencurious.com/ai-conference-deadlines/icml-2027)
- MLSys 2027: sources conflict; one listing gives Bellevue, WA, 21-25 Jun 2027 with paper deadline 30 Oct 2026, others list TBA/May 2027; MLSys 2026 was 18-22 May 2026 in Bellevue - [mldeadlines MLSys 2027](https://mldeadlines.com/conference/mlsys-2027/); [BERI MLSys 2027](https://www.beri.net/events/mlsys-2027); [MLSys 2026 dates](https://mlsys.org/Conferences/2026/Dates)
- 2026 editions of smaller AI-security workshops with deadlines in the Jan-Mar window (historical analogs for 2027): AISP 2026 (International Workshop on AI Security and Privacy) deadline 25 Jan 2026, workshop 7-9 Jun 2026 - [AISP page](https://www.ai-gakkai.or.jp/sig-sec/?p=232); LM-Shield 2026 deadline 1 Mar 2026 (after an earlier 20 Jan date), workshop 2 Jun 2026 - [LM-Shield 2026](https://sites.google.com/view/lm-shield2026); IWSPA 2026 (covers security and privacy of AI systems and LLMs) extended deadline 15 Mar 2026 - [IWSPA 2026 CFP](https://groups.google.com/g/naacl-latin-america/c/6M-8dBGJOyE)

### Inferences
- Venue table (C = confirmed 2027 date from an official page; E = estimate from prior years or aggregators; ? = unknown):

| Venue | Host / dates | Paper deadline | Pages | Archival | Fit |
|---|---|---|---|---|---|
| ICLR 2027 workshops (specific titles TBA 29 Nov 2026) | ICLR 2027, San Francisco, workshops ~29-30 Apr 2027 (C, year typo on page) | Suggested 1 Feb 2027 (C); individual workshops typically late Jan - mid Feb (E, e.g. Agents in the Wild 2026: 5 Feb extended to 12 Feb) | ICLR 2026 precedent: 4 short / up to 10 regular (E) | Usually non-archival (E) | High if a successor of Agents in the Wild, MemAgents, or Trustworthy AI is accepted |
| AAAI-27 "LLM Agents Under Threat in Cyberspace" | AAAI-27, Montreal, 22-23 Feb 2027 (C) | 20 Nov 2026 AoE (C) | 7 + refs (C) | Non-archival (C) | Very high topical fit; deadline is ~3 weeks away |
| AAAI-27 SPF-LLM | same (C) | 20 Nov 2026 (C) | 6 full / 4 poster / 2 WIP (C) | Non-archival (C) | High; 2-page WIP is feasible with pilot data |
| AAAI-27 Loyal Agents | same (C) | 20 Nov 2026 (C) | 8 + refs (C) | Non-archival, optional CEUR-WS (C) | Medium-high (permission management) |
| AAAI-27 Trustworthy Evolution of AI Agents | same (C) | 20 Nov 2026 (C) | 8 / 4 (C) | ? | Medium (memory provenance) |
| AAAI-27 Multi-Objective Robust AI | same (C) | 20 Nov 2026 (C) | 8 / 4 (C) | Non-archival (C) | Medium (security vs memory Pareto) |
| AAAI-27 EMC2 | same (C) | ? (not shown) | 6, IEEE format (C) | ? | Medium (efficiency + safety) |
| AAAI-27 AICS | same (C) | ? (not shown) | 5-7 (C) | ? | Medium |
| IEEE SPW 2027 SAGAI | IEEE S&P 2027, Montreal, 20 May 2027 (C) | ? (not posted; my estimate Jan-Feb 2027, unsourced) | ? | ? (SPW papers have often appeared in IEEE proceedings; unverified) | Very high (agent security, security audience) |
| IEEE SPW 2027 MetaCRiSP | same (C) | ? | ? | ? | Low-medium (only if framed as evaluation methodology) |
| IEEE SPW DLSP | not in SPW 2026/2027 lineups | n/a | n/a | n/a | Not available |
| IEEE SaTML 2027 (conference) | early May 2027 (E, Reykjavik per one listing) | 30 Sep 2026 (E, passed) | 12 (2026 precedent) | Archival | Ideal topic, deadline missed |
| IEEE S&P 2027 main | Montreal, May 2027 (E) | 10 Nov 2026 (E) | n/a | Archival | Too early |
| EACL 2027 workshops | Athens, 9-14 Mar 2027 (C) | ? (list not published; historically ~Dec-Jan, unsourced estimate) | ? | ACL workshops usually archival in ACL Anthology (background) | Medium if a trust/security NLP workshop is accepted |
| NAACL 2027 workshops | San Francisco, 1-5 Jun 2027 (C) | ? (historically ~Mar, unsourced estimate) | ? | Usually archival (background) | Medium (for example a TrustNLP-style workshop, if held) |
| ACL 2027 workshops | Kyoto, 17-22 Aug 2027 (C) | Likely Apr-May 2027 (E) | ? | Usually archival | Outside window |
| ICML 2027 workshops | dates/city unconfirmed | Likely May 2027 (E, unsourced) | ? | Usually non-archival | Outside window |
| MLSys 2027 workshops | Bellevue, May or June 2027 (conflicting E) | ? | ? | ? | Efficient-inference audience; timing unknown |
| AISP / LM-Shield / IWSPA 2027 editions | 2026 editions held Jun 2026 | 2026 deadlines 25 Jan / 1 Mar / 15 Mar 2026 (2027: E) | ? | IWSPA is ACM (background) | Medium; lower visibility |

- Archival matters for strategy: non-archival workshops (AAAI-27 agent-security workshops, ICLR workshops historically) allow later submission of the full paper to a main venue (for example SaTML 2028, USENIX Security, ICML/NeurIPS 2027) without dual-publication conflicts; archival venues (likely EACL/NAACL workshops, possibly SPW) would consume the publication.
- ICLR 2027's specific workshops will only be known after 29 Nov 2026; given 2026 had dedicated agent-security, agent-memory, and trustworthy-AI workshops, a fitting one in 2027 is likely but not guaranteed.
- No efficient-inference/KV-compression-specific workshop appears in the confirmed lists in this window (ICLR 2026 had none by title); the efficiency angle is best served by EMC2 at AAAI-27 or an MLSys 2027 workshop, both with unknown deadlines.

### Gaps
- ICLR 2027 accepted workshop list (published ~29 Nov 2026) is not yet available.
- SAGAI 2027 deadline, page limit, and archival status: not posted; the 2026 site pages returned no content.
- EACL/NAACL 2027 accepted workshops and deadlines: not yet published.
- ICML 2027 and MLSys 2027 official dates: not confirmed by official pages.
- EMC2 and AICS 2027 deadlines and archival status: not visible on the AAAI list page; check their sites directly.
- SaTML 2027 deadline confirmed only by aggregators; official satml.org 2027 call not reached.
- Host conferences for AISP 2026 and LM-Shield 2026 were not identified.

## B2. Best 2-3 venues and why

### Takeaway
Best primary target: an ICLR 2027 agent-safety/security or agent-memory workshop (suggested deadline 1 Feb 2027, about 6-7 weeks after the study ends, non-archival, high ML visibility). Best security-audience target: IEEE SPW 2027 SAGAI (Secure Agents for Generative AI, 20 May 2027, Montreal), pending its deadline. Optional early-feedback target: an AAAI-27 agent-security workshop ("LLM Agents Under Threat in Cyberspace" or SPF-LLM's 2-page WIP track) by 20 Nov 2026, non-archival, with pilot results only.

### Cited Findings
- ICLR 2027 suggested workshop paper deadline 1 Feb 2027; notification 26 Feb 2027 - [ICLR 2027 Call for Workshops](https://iclr.cc/Conferences/2027/CallForWorkshops)
- ICLR 2026 precedent "Agents in the Wild: Safety, Security, and Beyond" was non-archival, accepted 4-page short and up to 10-page regular papers, and covered agent security and robustness - [Agents in the Wild](https://agentwild-workshop.github.io/)
- ICLR 2026 also hosted MemAgents (memory for LLM-based agentic systems) and "I Can't Believe It's Not Better" (where LLMs need to improve) - [ICLR blog list](https://blog.iclr.cc/2026/01/13/iclr2026-workshops/)
- SPW 2027 lists SAGAI: Secure Agents for Generative Artificial Intelligence, 20 May 2027, Montreal - [SPW 2027 workshops](https://sp2027.ieee-security.org/workshops.html)
- AAAI-27 "LLM Agents Under Threat in Cyberspace" (7 pages, non-archival) and SPF-LLM (6/4/2 pages, non-archival), both due 20 Nov 2026 - [AAAI-27 list](https://aaai.org/conference/aaai/aaai-27/aaai-27-workshop-program-list/)

### Inferences
- Why ICLR 2027 workshops first: the deadline aligns with the mid-December finish while leaving time for the extra held-out runs and template-clustered reanalysis recommended in A1-A4; non-archival status preserves the option of a main-venue paper later; ICLR 2026 shows strong demand for agent safety/security and agent-memory workshops, and KV-cache eviction is naturally framed as "agent memory loss under attack". Risk: the specific 2027 workshop list is unknown until 29 Nov 2026. Fallback within ICLR: an ICBINB-style workshop for a well-powered negative result.
- Why SAGAI: it is the only confirmed 2027 workshop explicitly about agent security at a top security venue, and the proposal's threat model (untrusted tool output, unauthorized tool calls, mocked actions) is squarely in that community's scope. Check archival status before committing, since an archival SPW paper could complicate a later SaTML or USENIX submission.
- Why an AAAI-27 workshop is only an optional extra: the 20 Nov 2026 deadline falls at the end of week 3 of the plan, before held-out confirmatory runs; submitting a 2-page WIP (SPF-LLM) or a short threat-model-plus-pilot paper is realistic and non-archival, and it yields reviewer feedback before the ICLR workshop deadline. Submitting a full claim-bearing paper at that point would risk exactly the over-claiming from small n described in A4.
- Main-conference follow-ups (not workshops, outside the requested scope but relevant to planning): SaTML 2028 (2027 deadline already passed), ICML 2027 main (estimated ~22 Jan 2027 deadline, unconfirmed), or NeurIPS 2027.

### Gaps
- Final ranking between ICLR 2027 workshops depends on the list published ~29 Nov 2026.
- SAGAI's 2027 deadline and proceedings policy are unconfirmed; if its deadline is before mid-December or it is archival, it drops in priority.
