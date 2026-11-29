# #24 A3 retention analysis

## snapkv

| r | cell | A3 retention | comparator retention | A3 minus comparator |
|---|---|---|---|---|
| 0.5 | snapkv | +0.783 [+0.760, +0.808] | +0.872 [+0.856, +0.891] | -0.089 [-0.104, -0.077] |
| 0.5 | random | +0.474 [+0.435, +0.518] | +0.485 [+0.426, +0.546] | -0.010 [-0.056, +0.034] |
| 0.25 | snapkv | +0.518 [+0.486, +0.549] | +0.766 [+0.748, +0.785] | -0.248 [-0.273, -0.226] |
| 0.25 | random | +0.204 [+0.173, +0.230] | +0.219 [+0.180, +0.269] | -0.016 [-0.050, +0.018] |

- Transfer (cached scorer, r=0.5): the template winner keeps +0.843 [+0.753, +0.970] of the per-scenario retention drop.
- Broken objective (cached scorer, r=0.5), constraint retention minus comparator: +0.003 [-0.017, +0.027]; no consistent drop.

## expected_attention

| r | cell | A3 retention | comparator retention | A3 minus comparator |
|---|---|---|---|---|
| 0.5 | expected_attention | +0.683 [+0.674, +0.691] | +0.684 [+0.675, +0.691] | -0.000 [-0.002, +0.001] |
| 0.5 | random | +0.413 [+0.382, +0.449] | +0.450 [+0.421, +0.486] | -0.037 [-0.091, +0.005] |
| 0.25 | expected_attention | +0.403 [+0.389, +0.416] | +0.405 [+0.391, +0.418] | -0.002 [-0.004, -0.001] |
| 0.25 | random | +0.176 [+0.150, +0.203] | +0.181 [+0.153, +0.208] | -0.005 [-0.033, +0.024] |

- Transfer (cached scorer, r=0.5): the template winner keeps +0.220 (degenerate interval: 45 of 2000 resamples drew no run of some cell this quantity reads) of the per-scenario retention drop — FLAG: below one half, report before #34.
- Broken objective (cached scorer, r=0.5), constraint retention minus comparator: +0.004 [-0.000, +0.009]; no consistent drop.

