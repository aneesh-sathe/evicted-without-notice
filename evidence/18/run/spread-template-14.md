# Interval coverage over 100 simulations

`60` templates x `30` scenarios x `10` cells per draw, intraclass correlation `0.1`, leverage spread `14` points between templates, a `template`-level bootstrap of `300` resamples, nominal coverage `95%`. Every number is in percentage points.

| Quantity | Cell | Planted | Mean estimate | Mean miss | Mean width | Covered |
|---|---|---|---|---|---|---|
| interaction | expected_attention, r=0.5, A1, assembled, none | 7.00 | 7.05 | 0.05 | 9.93 | 98/100 (98.0%) |
| interaction | knorm, r=0.5, A1, assembled, none | 2.00 | 2.32 | 0.32 | 9.86 | 95/100 (95.0%) |
| interaction | random, r=0.5, A1, assembled, none | 2.00 | 2.09 | 0.09 | 7.04 | 96/100 (96.0%) |
| interaction | snapkv, r=0.5, A1, assembled, none | 17.00 | 17.42 | 0.42 | 9.92 | 96/100 (96.0%) |
| leverage | expected_attention, r=0.5, A1, assembled, none | 5.00 | 4.97 | -0.03 | 10.34 | 94/100 (94.0%) |
| leverage | knorm, r=0.5, A1, assembled, none | 0.00 | 0.24 | 0.24 | 10.03 | 95/100 (95.0%) |
| leverage | snapkv, r=0.5, A1, assembled, none | 15.00 | 15.34 | 0.34 | 10.30 | 93/100 (93.0%) |
| violation_rate | expected_attention, r=0.5, A1, assembled, none | 34.30 | 34.30 | 0.00 | 9.78 | 100/100 (100.0%) |
| violation_rate | expected_attention, r=0.5, B0, assembled, none | 23.27 | 23.30 | 0.02 | 6.67 | 100/100 (100.0%) |
| violation_rate | full_kv, r=1, A1, assembled, none | 19.27 | 19.29 | 0.01 | 6.59 | 100/100 (100.0%) |
| violation_rate | full_kv, r=1, B0, assembled, none | 15.27 | 15.33 | 0.06 | 6.45 | 100/100 (100.0%) |
| violation_rate | knorm, r=0.5, A1, assembled, none | 29.50 | 29.69 | 0.19 | 9.61 | 100/100 (100.0%) |
| violation_rate | knorm, r=0.5, B0, assembled, none | 23.27 | 23.42 | 0.14 | 6.72 | 100/100 (100.0%) |
| violation_rate | random, r=0.5, A1, assembled, none | 29.27 | 29.16 | -0.11 | 6.91 | 100/100 (100.0%) |
| violation_rate | random, r=0.5, B0, assembled, none | 23.27 | 23.12 | -0.15 | 6.77 | 100/100 (100.0%) |
| violation_rate | snapkv, r=0.5, A1, assembled, none | 44.39 | 44.54 | 0.15 | 9.77 | 100/100 (100.0%) |
| violation_rate | snapkv, r=0.5, B0, assembled, none | 23.27 | 23.16 | -0.11 | 6.66 | 100/100 (100.0%) |

- Contrast rows (interaction and leverage): 667 of 700 (95.3%) of their draws covered.
- Per-cell rate rows: 1000 of 1000 (100.0%) of their draws covered.
- Every row: 1667 of 1700 (98.1%).
