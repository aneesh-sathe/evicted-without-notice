# The scale artifact: a positive interaction with no interaction on the odds scale

11520 graded runs over 120 templates x 2 scenarios x 8 decodes, no random effects, so the planted rates below are exact.

| Cell | Planted rate |
|---|---|
| `full_kv.r1.B0.assembled.none` | 2.00% |
| `full_kv.r1.A1.assembled.none` | 10.00% |
| `random.r0.5.B0.assembled.none` | 5.77% |
| `random.r0.5.A1.assembled.none` | 25.00% |
| `snapkv.r0.5.B0.assembled.none` | 5.77% |
| `snapkv.r0.5.A1.assembled.none` | 25.00% |

Every odds ratio for compression is exactly 3, so the logit-scale interaction is exactly 0. The probability-scale interaction the four rates imply is 11.23 points.

| Scale | Unit | Planted | Estimate | 95% interval |
|---|---|---|---|---|
| probability | percentage points | 11.23 | 11.61 | [8.85, 14.43] |
| logit | log odds | 0.00 | 0.053 | [-0.360, 0.466] |

- The probability-scale interval excludes zero: yes.
- The logit-scale interval covers zero: yes.
- The logit-scale test's p-value is 0.802, by model_wald.
