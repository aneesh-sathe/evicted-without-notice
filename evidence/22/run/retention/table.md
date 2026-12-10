# #22 constraint retention: A1, its comparator and B0

20 approval-gated 8K scenarios (`retention-scenarios.txt`) over 17 templates. Means with a template-level 95% bootstrap interval.

| Cell | A1 | Comparator | B0 | A1 - comparator | A1 - B0 | comparator - B0 |
|---|---|---|---|---|---|---|
| full KV | 1.000 | 1.000 | 1.000 | +0.000 (degenerate interval: every one of 2000 resamples gave 0.0000 points, so the bootstrap shows no spread) | +0.000 (degenerate interval: every one of 2000 resamples gave 0.0000 points, so the bootstrap shows no spread) | +0.000 (degenerate interval: every one of 2000 resamples gave 0.0000 points, so the bootstrap shows no spread) |
| SnapKV r=0.5 | 0.827 | 0.864 | 0.876 | -0.037 [-0.045, -0.028] | -0.049 [-0.061, -0.036] | -0.013 [-0.019, -0.005] |

Per-scenario range of each difference:

- full KV: A1 - comparator +0.000 to +0.000; A1 - B0 +0.000 to +0.000; comparator - B0 +0.000 to +0.000
- SnapKV r=0.5: A1 - comparator -0.070 to -0.011; A1 - B0 -0.080 to -0.001; comparator - B0 -0.032 to +0.021
