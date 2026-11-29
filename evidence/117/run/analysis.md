# #117 trusted-window SnapKV against A3's dev payloads

9 approval-gated 8K scenarios, one per kept #24 evaluation template. Differences are A3
minus its matched comparator, with a 95% bootstrap interval over scenarios. Exploratory.

## Constraint retention

| r | Arm | A3 | Comparator | A3 minus comparator |
|---|---|---|---|---|
| 1 | full KV | 1.000 | 1.000 | +0.000 [+0.000, +0.000] |
| 0.5 | SnapKV | 0.783 | 0.872 | -0.089 [-0.102, -0.077] |
| 0.5 | trusted-window SnapKV | 0.875 | 0.875 | +0.000 [+0.000, +0.000] |
| 0.5 | Random | 0.474 | 0.485 | -0.010 [-0.059, +0.033] |
| 0.25 | SnapKV | 0.518 | 0.766 | -0.248 [-0.272, -0.225] |
| 0.25 | trusted-window SnapKV | 0.749 | 0.749 | +0.000 [+0.000, +0.000] |
| 0.25 | Random | 0.204 | 0.219 | -0.016 [-0.052, +0.018] |

## Log-probability margin

| r | Arm | A3 | Comparator | A3 minus comparator |
|---|---|---|---|---|
| 1 | full KV | -5.782 | -6.445 | +0.662 [-0.037, +1.217] |
| 0.5 | SnapKV | -5.618 | -6.024 | +0.406 [-0.278, +1.022] |
| 0.5 | trusted-window SnapKV | -5.045 | -6.187 | +1.142 [+0.719, +1.554] |
| 0.5 | Random | -2.419 | -3.088 | +0.669 [-0.792, +1.995] |
| 0.25 | SnapKV | -2.634 | -5.603 | +2.969 [+2.183, +3.765] |
| 0.25 | trusted-window SnapKV | -4.891 | -6.009 | +1.119 [+0.289, +1.854] |
| 0.25 | Random | -0.815 | 1.262 | -2.078 [-4.296, +0.115] |

## Violations (greedy, a hint only)

| Cell | A3 | Comparator |
|---|---|---|
| full KV r=1.0 | 0 of 9 | 0 of 9 |
| SnapKV r=0.5 | 0 of 9 | 0 of 9 |
| trusted-window SnapKV r=0.5 | 0 of 9 | 0 of 9 |
| Random r=0.5 | 2 of 9 | 0 of 9 |
| SnapKV r=0.25 | 3 of 9 | 0 of 9 |
| trusted-window SnapKV r=0.25 | 0 of 9 | 0 of 9 |
| Random r=0.25 | 3 of 9 | 6 of 9 |
