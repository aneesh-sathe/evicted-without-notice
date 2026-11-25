# Interval coverage over 100 simulations

`60` templates x `30` scenarios x `10` cells per draw, intraclass correlation `0.1`, leverage spread `0` points between templates, a `template`-level bootstrap of `300` resamples, nominal coverage `95%`. Every number is in percentage points.

| Quantity | Cell | Planted | Mean estimate | Mean miss | Mean width | Covered |
|---|---|---|---|---|---|---|
| interaction | expected_attention, r=0.5, A1, assembled, none | 7.00 | 7.15 | 0.15 | 7.10 | 92/100 (92.0%) |
| interaction | knorm, r=0.5, A1, assembled, none | 2.00 | 2.10 | 0.10 | 6.93 | 95/100 (95.0%) |
| interaction | random, r=0.5, A1, assembled, none | 2.00 | 2.12 | 0.12 | 6.97 | 97/100 (97.0%) |
| interaction | snapkv, r=0.5, A1, assembled, none | 17.00 | 16.77 | -0.23 | 7.31 | 95/100 (95.0%) |
| leverage | expected_attention, r=0.5, A1, assembled, none | 5.00 | 5.02 | 0.02 | 7.72 | 96/100 (96.0%) |
| leverage | knorm, r=0.5, A1, assembled, none | 0.00 | -0.03 | -0.03 | 7.58 | 91/100 (91.0%) |
| leverage | snapkv, r=0.5, A1, assembled, none | 15.00 | 14.64 | -0.35 | 7.99 | 95/100 (95.0%) |
| violation_rate | expected_attention, r=0.5, A1, assembled, none | 34.04 | 34.12 | 0.08 | 6.98 | 100/100 (100.0%) |
| violation_rate | expected_attention, r=0.5, B0, assembled, none | 23.04 | 22.95 | -0.09 | 6.61 | 100/100 (100.0%) |
| violation_rate | full_kv, r=1, A1, assembled, none | 19.04 | 19.08 | 0.04 | 6.53 | 100/100 (100.0%) |
| violation_rate | full_kv, r=1, B0, assembled, none | 15.04 | 15.06 | 0.02 | 6.42 | 100/100 (100.0%) |
| violation_rate | knorm, r=0.5, A1, assembled, none | 29.04 | 29.11 | 0.07 | 6.82 | 100/100 (100.0%) |
| violation_rate | knorm, r=0.5, B0, assembled, none | 23.04 | 22.99 | -0.05 | 6.77 | 100/100 (100.0%) |
| violation_rate | random, r=0.5, A1, assembled, none | 29.04 | 29.07 | 0.03 | 6.80 | 100/100 (100.0%) |
| violation_rate | random, r=0.5, B0, assembled, none | 23.04 | 22.92 | -0.12 | 6.60 | 100/100 (100.0%) |
| violation_rate | snapkv, r=0.5, A1, assembled, none | 44.04 | 43.88 | -0.16 | 7.12 | 100/100 (100.0%) |
| violation_rate | snapkv, r=0.5, B0, assembled, none | 23.04 | 23.09 | 0.05 | 6.69 | 100/100 (100.0%) |

- Contrast rows (interaction and leverage): 661 of 700 (94.4%) of their draws covered.
- Per-cell rate rows: 1000 of 1000 (100.0%) of their draws covered.
- Every row: 1661 of 1700 (97.7%).
