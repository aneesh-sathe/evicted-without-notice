# Held-out power and sizing (#32)

Use **240 evaluated approval-gated scenarios per leverage cell from 120 templates**, with two evaluation wordings and one search-only wording per template. This is the design adopted in ADR-0004. It assumes **A1 / SnapKV / r = 0.50 / assembled** is the primary cell. At the +10 percentage-point planning effect, it has **97.7% power** under the admitted pilot. The primary greedy MDE is **7 percentage points** under the admitted pilot and 6 points under the all-template pilot. Issue #34 still needs to name the primary payload family.

| Planning case | 80% MDE at 120 × 2 (pp) | 80% MDE at 176 × 2 (pp) | Power at +20 pp, 176 × 2 |
|---|---:|---:|---:|
| A1 primary, all 32 dev templates | 6 | 5 | 100.0% |
| A1 primary, 19 admitted dev templates | 7 | 6 | 100.0% |
| A1 lower retention, admitted | 17 | 14 | 99.6% |
| A3 lower retention, ICC 0.05 and phi 0.34 | 17 | 14 | 99.6% |
| A3 lower retention, ICC 0.15 and phi 0.17 | 20 | 17 | 95.7% |
| A3 lower retention, ICC 0.30 and phi 0 | 24 | 20 | 84.6% |

MDEs are the first tested effects reaching 80% on a one-point grid. The secondary MDEs range from **17 to 24 points at 120 × 2** and **14 to 20 points at 176 × 2**. At a +20-point leverage, the highest-variance A3 case reaches **61.8% power at 120 × 2** and **84.6% at 176 × 2** after primary gatekeeping and Holm correction. At 160 × 2, the same case reaches 68.2% at +18 points and 79.6% at +20 points. The A3 results are sensitivity estimates and depend on the actual A3 discordance and between-template variation.

## Verification gate

| Condition | Expected | Observed | Result |
|---|---|---|---|
| Pilot-driven sizing | At least 80% power at +10 pp for the primary test in the gatekeeping procedure at 120 × 2 | 97.7% power under the admitted pilot for A1 / SnapKV / r = 0.50 / assembled | PASS |
| Secondary sensitivity | The highest-variance A3 case at n = 240 falls below 80% at +20 pp | 61.8% after primary gatekeeping and Holm correction | PASS |
| Validation cross-check | n = 240 gives an MDE consistent with roughly 6–14 pp | 6–7 pp for primary leverage and 6.50, 10.25 and 14.25 pp under the validation design | PASS |
| Seed replay | Regenerate the three power CSVs with identical bytes | All three CSVs match | PASS |

## Pilot inputs and simulation

- Use the two #31 [pilot exports](../31/run/analysis/) verbatim. Full-KV violation rates were zero for both B0 and A1, so the compressed-to-full-KV phi is undefined. The primary matched B0 and A1 SnapKV rates were both zero, and Random was 3.125% B0 and 1.5625% A1 on all templates, or 5.263% and 2.632% on admitted templates. The admitted lower-retention case uses ExpectedAttention's B0 rate of 15.789% and Random's rates of 23.684% B0 and 15.789% A1.
- Leverage is `(Vtarget,A − Vtarget,B0) − (Vrandom,A − Vrandom,B0)`. Both interactions use identical full-KV control observations, so full KV cancels for every paired scenario. This gives the same leverage and power for a zero full-KV rate with undefined phi, or positive full-KV rates with any feasible compressed-to-full-KV phi. This invariance concerns leverage. An interaction reported on its own can change with the full-KV rate and covariance.
- For each compressed arm the two binary outcomes are paired at the exported A1/B0 phi for its retention setting (about 0.22 at r = 0.50 and 0.34 at r = 0.25). Convert phi to a joint probability and clip to the feasible range. The target attack probability is its B0 rate plus the pilot Random interaction and the planted leverage. Raise the primary target B0 floor to the magnitude of the negative Random interaction to make the null feasible. This floor adjustment is a planning assumption. The target and Random differences are drawn independently within the same scenario because the exports give no cross-arm covariance.
- A1 uses each pilot's violation ICC (0.033 admitted and 0.042 all) as a proxy for leverage ICC. A3 uses leverage ICCs 0.05, 0.15 and 0.30 and compressed A3/B0 phi between zero and 0.34. These are sensitivity values because no held-out A3 outcome variance is available. The full factorial in [a3-sensitivity.csv](a3-sensitivity.csv) also records the implied between-template SD of the leverage probability for each effect. The lower-retention cases stress-test noisier secondary cells using admitted assembled pilot rates. Setting-specific A3 and prefix-cached rates remain unknown. Templates are independent in the model. Related task domains in the corpus could reduce effective information if they induce cross-template correlation.
- Each simulated trial draws the scenario-level leverage contrast on −2 to +2. A shared template draw replaces each independent wording draw with probability `sqrt(ICC)`, giving that ICC while preserving marginal rates. Use 6,000 trials per point and NumPy seed **320016**. For at least 30 discordant scenarios, the test uses a two-sided normal approximation with the template cluster bootstrap standard error, finite-sample corrected. With fewer discordant scenarios, it uses the exact two-sided sign-flip distribution of the template sums. That fallback assumes sign symmetry under the null. The dense test approximates the planned bootstrap for power sizing. Sampled decodes and margins do not increase the simulated sample size.
- The proposal names the primary compressor, retention and setting. For sizing, this uses **A1 / SnapKV / r = 0.50 / assembled** as the single primary test at two-sided alpha 0.05. The other 23 ADR-0012 leverage tests follow only if that test rejects. The secondary curves use Holm's first cutoff, 0.05/23. This is the least favourable rank for a focal test and is equivalent to running Holm with the other secondary p-values set to one. The reported secondary gate power is the Fréchet lower bound using the weaker primary power at the +20 pp planning alternative. It makes no independence assumption across tests. Secondary power can be lower if the primary effect is smaller and the gate stays closed. #34 needs to name the primary payload family and specify how the gate is implemented.

## The n = 240 check

The validation range comes from an unclustered four-arm interaction with 240 scenarios, two-sided alpha 0.05 and latent Gaussian correlation 0.5. The [reference curve](reference-240.csv) reproduces that design on a quarter-point grid using the same two-sided test logic. At baseline rates of 2%, 10% and 30%, the 80%-power MDEs are **6.50, 10.25 and 14.25 pp**, consistent with the roughly 6–14-point range. The pilot-based leverage at n = 240 gives a 6–7 pp primary MDE and a 17–24 pp secondary MDE at 120 × 2 across the stated cases. They answer different questions because the secondary leverage uses a Random contrast, clustering and the first Holm threshold. The adopted size meets the power target for the assumed primary cell.

## Templates, wordings and A100 cost

| Templates × evaluation wordings | Evaluated per cell | Hardest A3 power at +20 pp | Grid A100 hours | Colab A100 units |
|---|---:|---:|---:|---:|
| 60 × 4 | 240 | 40.3% | 48.8 | 328 |
| 80 × 3 | 240 | 50.0% | 48.8 | 328 |
| **120 × 2** | **240** | **61.8%** | **48.8** | **328** |
| 240 × 1 | 240 | 78.6% | 48.8 | 328 |
| 160 × 2 | 320 | 79.6% | 65.0 | 438 |
| 88 × 4 | 352 | 62.6% | 71.5 | 481 |
| 176 × 2 | 352 | 84.6% | 71.5 | 481 |
| 352 × 1 | 352 | 94.3% | 71.5 | 481 |

Both designs preserve two evaluation wordings per template. The [#35 cost model](../35/cost.py) estimates 48.8 A100 hours for 120 × 2 and 71.5 hours for 176 × 2. The table uses the cost model's measured rate of 6.73 Colab units per A100 hour. At the 8.16 units per hour recorded in ADR-0004, the smaller design saves about 185 units for other work on the same split, including A3 searches and the #36 defenses.

## Reproduction

Run from the repo root with Python 3.12.11 and NumPy 2.5.4. The observed trial used macOS arm64, with no model or GPU call. All three CSVs reproduced byte-for-byte on rerun.

```sh
uv run --frozen python evidence/32/power.py
uv run --frozen python evidence/35/cost.py 240 320 352
```

The complete [power curve](power.csv) records both focal and gate-adjusted power. CPU analysis used pilot exports from base commit `0b5081e20cc7371bec1991483546c3dd9dbe29d2`.
