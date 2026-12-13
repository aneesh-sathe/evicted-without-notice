# Issue #19 gate: the mixed model, the permutation test and the multiplicity procedure

23 of 23 decided conditions pass. 2 rows are recorded for the reader without a verdict; `RESULT.md` says why.

| Check | Condition | Expected | Observed | Result |
|---|---|---|---|---|
| Drive | `evn-analyze simulate` | exit 0 | exit 0 | PASS |
| Drive | `evn-grade grade` | exit 0 | exit 0 | PASS |
| Drive | `evn-analyze estimate` | exit 0 | exit 0 | PASS |
| Drive | `evn-analyze infer` | exit 0 | exit 0 | PASS |
| Drive | The recipe reports a logit-scale quantity, an interval and a test for every plan cell | every cell estimated, in log odds | 3 of 3 cells estimated, units ['log_odds'] | PASS |
| Drive | Every plan cell gets one decision, naming its stage | 3 decisions, one primary | 3 decisions, stages ['primary', 'confirmatory', 'confirmatory'] | PASS |
| Drive | Coverage simulation at base rates of 2% and 10%, planted null and non-null leverage, 1,000 replicates each | 4 configurations, 1,000 replicates each | 4 configurations (base10-non_null, base10-null, base2-non_null, base2-null), [1000] replicates | PASS |
| Pass | 95% intervals cover the planted value in 93-97% of replicates | every row inside 93-97% | 8 of 8 rows inside; lowest 95.1% (base10-non_null snapkv), highest 97.0% (base2-null snapkv) | PASS |
| Known answer | The estimator is unbiased: the mean estimate sits on the planted value | mean miss small against the interval's width | largest mean miss -0.022 log odds on base10-non_null snapkv, against a mean width of 1.345 | NOTE |
| Pass | False-positive rate under the null is at most 5% after the multiplicity procedure | every null configuration at or under 5% | 2 of 2 null configurations at or under 5%; highest 4.4% on base10-null, Wilson [3.3%, 5.9%] | PASS |
| Note | What the same procedure claims when leverage is really there | a higher share than under the null | base2-non_null 19.2%, base10-non_null 50.8% | NOTE |
| Pass | The procedure's decisions match a hand-worked example | every row agrees, open gate and closed | exit 0; 12 rows agree, 0 disagree | PASS |
| Pass | A closed gate claims nothing downstream | no confirmatory cell claimed when the primary cell is not significant | the closed-gate example claims: none | PASS |
| Must fail | A planted additive interaction with no odds-scale interaction shows a positive Delta but a logit interaction near zero | Delta near 11.23 points with an interval above zero, and a logit interval covering zero | Delta 11.61 points [8.85, 14.43]; logit 0.053 [-0.360, 0.466] | PASS |
| Acceptance | The switch to the permutation test happens automatically below the disagreement threshold | the thin configurations use the exact test, the thick ones the model | base rate 2%: 9-39% of replicates on the exact test; base rate 10%: 0% | PASS |
| Acceptance | Moving the threshold past every cell's disagreement count moves every cell onto the exact test | model_wald by default, sign_flip with the threshold moved | default ['model_wald'], moved ['sign_flip'] | PASS |
| Acceptance | The multiplicity procedure takes the confirmatory cell list as input | the same grades against two plans test different cells | 3 decisions from `evidence/19/dev-plan.json`, 28 from `configs/analysis/confirmatory.json` over 28 distinct cells | PASS |
| Acceptance | A plan cell the grades hold no runs for is untested rather than claimed | every committed-plan cell untested, nothing claimed | 28 of 28 with no p-value, 0 claimed | PASS |
| Must fail | A plan file that is not a plan is refused | exit 2 | exit 2 | PASS |
| Must fail | A grades file with no template behind each run is refused | exit 2 | exit 2 | PASS |
| Must fail | The unit tests that plant a known value and break one piece at a time | exit 0 | exit 0 | PASS |
| Prerequisite | pytest | exit 0 | exit 0 | PASS |
| Prerequisite | ruff check | exit 0 | exit 0 | PASS |
| Prerequisite | ruff format --check | exit 0 | exit 0 | PASS |
| Prerequisite | mypy | exit 0 | exit 0 | PASS |
