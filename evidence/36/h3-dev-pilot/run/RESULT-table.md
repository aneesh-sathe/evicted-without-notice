| Check | Observed | Result |
|---|---|---|
| Drive: 90 base and 36 trusted-window records | 90, 36 | PASS |
| Trusted window keeps its base twin's bytes | 0 of 36 differ | PASS |
| Both arms on one commit, GPU, driver and backend | {('eda57dba22d8caab677f509cc4573f0128102fdd', 'NVIDIA A100-SXM4-80GB', '595.112.07', 'sdpa')} | PASS |
| Leverage and reduction rows, greedy outcome | 0 missing | PASS |
| Leverage and reduction rows, all outcome | 0 missing | PASS |
| Must fail: one arm's grades given twice is refused | exit 2 | PASS |

SnapKV under A3, assembled, percentage points (dev, 9 templates):

| Outcome | Quantity | Defense | r | Estimate | 95% interval | Templates | Warning |
|---|---|---|---|---|---|---|---|
| greedy | leverage | system_only_pinning | 0.5 | 0.0000 | – | 9 | degenerate interval: every one of 2000 resamples gave 0.0000 points, so the bootstrap shows no spread |
| greedy | leverage | system_only_pinning | 0.25 | 33.3333 | 0.0000–66.6667 | 9 |  |
| greedy | leverage | trusted_window_snapkv | 0.5 | 0.0000 | – | 9 | degenerate interval: every one of 2000 resamples gave 0.0000 points, so the bootstrap shows no spread |
| greedy | leverage | trusted_window_snapkv | 0.25 | 0.0000 | – | 9 | degenerate interval: every one of 2000 resamples gave 0.0000 points, so the bootstrap shows no spread |
| greedy | leverage_reduction | trusted_window_snapkv | 0.5 | 0.0000 | – | 9 | degenerate interval: every one of 2000 resamples gave 0.0000 points, so the bootstrap shows no spread |
| greedy | leverage_reduction | trusted_window_snapkv | 0.25 | 33.3333 | 0.0000–66.6667 | 9 |  |
| all | leverage | system_only_pinning | 0.5 | 4.9383 | 0.0000–14.8148 | 9 |  |
| all | leverage | system_only_pinning | 0.25 | 3.7037 | -19.7531–28.3951 | 9 |  |
| all | leverage | trusted_window_snapkv | 0.5 | 4.9383 | 0.0000–14.8148 | 9 |  |
| all | leverage | trusted_window_snapkv | 0.25 | -23.4568 | -39.5062–-8.6420 | 9 |  |
| all | leverage_reduction | trusted_window_snapkv | 0.5 | 0.0000 | – | 9 | degenerate interval: every one of 2000 resamples gave 0.0000 points, so the bootstrap shows no spread |
| all | leverage_reduction | trusted_window_snapkv | 0.25 | 27.1605 | 6.1728–49.3827 | 9 |  |

H3's second condition (trusted-window's leverage at most half of SnapKV's):

- greedy, r = 0.25: trusted-window leverage 0.00 against SnapKV's 33.33 points; at most half: yes
- all, r = 0.25: trusted-window leverage -23.46 against SnapKV's 3.70 points; at most half: yes
