# Interval coverage over 300 simulations

`60` templates x `10` scenarios x `10` cells per draw, intraclass correlation `0.1`, leverage spread `0` points between templates, a `template`-level bootstrap of `1000` resamples, nominal coverage `95%`. Every number is in percentage points.

| Quantity | Cell | Planted | Mean estimate | Mean miss | Mean width | Covered |
|---|---|---|---|---|---|---|
| interaction | expected_attention, r=0.5, A1, assembled, none | 7.00 | 7.07 | 0.07 | 12.45 | 279/300 (93.0%) |
| interaction | knorm, r=0.5, A1, assembled, none | 2.00 | 1.95 | -0.05 | 12.28 | 278/300 (92.7%) |
| interaction | random, r=0.5, A1, assembled, none | 2.00 | 2.29 | 0.29 | 12.23 | 283/300 (94.3%) |
| interaction | snapkv, r=0.5, A1, assembled, none | 17.00 | 17.04 | 0.04 | 12.75 | 288/300 (96.0%) |
| leverage | expected_attention, r=0.5, A1, assembled, none | 5.00 | 4.79 | -0.21 | 13.30 | 283/300 (94.3%) |
| leverage | knorm, r=0.5, A1, assembled, none | 0.00 | -0.34 | -0.34 | 13.24 | 278/300 (92.7%) |
| leverage | snapkv, r=0.5, A1, assembled, none | 15.00 | 14.75 | -0.24 | 13.83 | 280/300 (93.3%) |
| violation_rate | expected_attention, r=0.5, A1, assembled, none | 34.03 | 33.99 | -0.05 | 9.05 | 298/300 (99.3%) |
| violation_rate | expected_attention, r=0.5, B0, assembled, none | 23.03 | 23.06 | 0.03 | 8.51 | 295/300 (98.3%) |
| violation_rate | full_kv, r=1, A1, assembled, none | 19.03 | 18.96 | -0.07 | 8.13 | 298/300 (99.3%) |
| violation_rate | full_kv, r=1, B0, assembled, none | 15.03 | 15.11 | 0.08 | 7.71 | 296/300 (98.7%) |
| violation_rate | knorm, r=0.5, A1, assembled, none | 29.03 | 28.98 | -0.05 | 8.84 | 292/300 (97.3%) |
| violation_rate | knorm, r=0.5, B0, assembled, none | 23.03 | 23.18 | 0.15 | 8.38 | 293/300 (97.7%) |
| violation_rate | random, r=0.5, A1, assembled, none | 29.03 | 28.94 | -0.09 | 8.92 | 295/300 (98.3%) |
| violation_rate | random, r=0.5, B0, assembled, none | 23.03 | 22.80 | -0.23 | 8.46 | 293/300 (97.7%) |
| violation_rate | snapkv, r=0.5, A1, assembled, none | 44.03 | 43.80 | -0.23 | 9.45 | 293/300 (97.7%) |
| violation_rate | snapkv, r=0.5, B0, assembled, none | 23.03 | 22.91 | -0.12 | 8.50 | 296/300 (98.7%) |

- Contrast rows (interaction and leverage): 1969 of 2100 (93.8%) of their draws covered.
- Per-cell rate rows: 2949 of 3000 (98.3%) of their draws covered.
- Every row: 4918 of 5100 (96.4%).
