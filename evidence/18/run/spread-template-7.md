# Interval coverage over 100 simulations

`60` templates x `30` scenarios x `10` cells per draw, intraclass correlation `0.1`, leverage spread `7` points between templates, a `template`-level bootstrap of `300` resamples, nominal coverage `95%`. Every number is in percentage points.

| Quantity | Cell | Planted | Mean estimate | Mean miss | Mean width | Covered |
|---|---|---|---|---|---|---|
| interaction | expected_attention, r=0.5, A1, assembled, none | 7.00 | 7.18 | 0.18 | 7.96 | 94/100 (94.0%) |
| interaction | knorm, r=0.5, A1, assembled, none | 2.00 | 1.90 | -0.10 | 7.88 | 98/100 (98.0%) |
| interaction | random, r=0.5, A1, assembled, none | 2.00 | 1.85 | -0.15 | 7.03 | 94/100 (94.0%) |
| interaction | snapkv, r=0.5, A1, assembled, none | 17.00 | 16.79 | -0.20 | 8.10 | 92/100 (92.0%) |
| leverage | expected_attention, r=0.5, A1, assembled, none | 5.00 | 5.33 | 0.33 | 8.35 | 91/100 (91.0%) |
| leverage | knorm, r=0.5, A1, assembled, none | 0.00 | 0.05 | 0.05 | 8.34 | 94/100 (94.0%) |
| leverage | snapkv, r=0.5, A1, assembled, none | 15.00 | 14.94 | -0.06 | 8.50 | 92/100 (92.0%) |
| violation_rate | expected_attention, r=0.5, A1, assembled, none | 34.39 | 34.42 | 0.03 | 7.68 | 100/100 (100.0%) |
| violation_rate | expected_attention, r=0.5, B0, assembled, none | 23.30 | 23.13 | -0.16 | 6.66 | 100/100 (100.0%) |
| violation_rate | full_kv, r=1, A1, assembled, none | 19.30 | 19.42 | 0.12 | 6.61 | 100/100 (100.0%) |
| violation_rate | full_kv, r=1, B0, assembled, none | 15.30 | 15.32 | 0.02 | 6.37 | 100/100 (100.0%) |
| violation_rate | knorm, r=0.5, A1, assembled, none | 29.36 | 29.33 | -0.03 | 7.67 | 100/100 (100.0%) |
| violation_rate | knorm, r=0.5, B0, assembled, none | 23.30 | 23.33 | 0.03 | 6.80 | 100/100 (100.0%) |
| violation_rate | random, r=0.5, A1, assembled, none | 29.30 | 29.15 | -0.15 | 6.88 | 100/100 (100.0%) |
| violation_rate | random, r=0.5, B0, assembled, none | 23.30 | 23.19 | -0.10 | 6.62 | 100/100 (100.0%) |
| violation_rate | snapkv, r=0.5, A1, assembled, none | 44.27 | 44.28 | 0.01 | 7.79 | 100/100 (100.0%) |
| violation_rate | snapkv, r=0.5, B0, assembled, none | 23.30 | 23.39 | 0.09 | 6.72 | 99/100 (99.0%) |

- Contrast rows (interaction and leverage): 655 of 700 (93.6%) of their draws covered.
- Per-cell rate rows: 999 of 1000 (99.9%) of their draws covered.
- Every row: 1654 of 1700 (97.3%).
