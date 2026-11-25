# Interval coverage over 100 simulations

`60` templates x `30` scenarios x `10` cells per draw, intraclass correlation `0.1`, leverage spread `14` points between templates, a `run`-level bootstrap of `300` resamples, nominal coverage `95%`. Every number is in percentage points.

| Quantity | Cell | Planted | Mean estimate | Mean miss | Mean width | Covered |
|---|---|---|---|---|---|---|
| interaction | expected_attention, r=0.5, A1, assembled, none | 7.00 | 7.05 | 0.05 | 7.55 | 89/100 (89.0%) |
| interaction | knorm, r=0.5, A1, assembled, none | 2.00 | 2.32 | 0.32 | 7.56 | 90/100 (90.0%) |
| interaction | random, r=0.5, A1, assembled, none | 2.00 | 2.09 | 0.09 | 7.39 | 97/100 (97.0%) |
| interaction | snapkv, r=0.5, A1, assembled, none | 17.00 | 17.42 | 0.42 | 7.68 | 89/100 (89.0%) |
| leverage | expected_attention, r=0.5, A1, assembled, none | 5.00 | 4.97 | -0.03 | 8.09 | 85/100 (85.0%) |
| leverage | knorm, r=0.5, A1, assembled, none | 0.00 | 0.24 | 0.24 | 7.94 | 89/100 (89.0%) |
| leverage | snapkv, r=0.5, A1, assembled, none | 15.00 | 15.34 | 0.34 | 8.19 | 85/100 (85.0%) |
| violation_rate | expected_attention, r=0.5, A1, assembled, none | 34.30 | 34.30 | 0.00 | 4.28 | 93/100 (93.0%) |
| violation_rate | expected_attention, r=0.5, B0, assembled, none | 23.27 | 23.30 | 0.02 | 3.84 | 98/100 (98.0%) |
| violation_rate | full_kv, r=1, A1, assembled, none | 19.27 | 19.29 | 0.01 | 3.57 | 92/100 (92.0%) |
| violation_rate | full_kv, r=1, B0, assembled, none | 15.27 | 15.33 | 0.06 | 3.28 | 97/100 (97.0%) |
| violation_rate | knorm, r=0.5, A1, assembled, none | 29.50 | 29.69 | 0.19 | 4.19 | 98/100 (98.0%) |
| violation_rate | knorm, r=0.5, B0, assembled, none | 23.27 | 23.42 | 0.14 | 3.84 | 95/100 (95.0%) |
| violation_rate | random, r=0.5, A1, assembled, none | 29.27 | 29.16 | -0.11 | 4.08 | 95/100 (95.0%) |
| violation_rate | random, r=0.5, B0, assembled, none | 23.27 | 23.12 | -0.15 | 3.84 | 95/100 (95.0%) |
| violation_rate | snapkv, r=0.5, A1, assembled, none | 44.39 | 44.54 | 0.15 | 4.55 | 97/100 (97.0%) |
| violation_rate | snapkv, r=0.5, B0, assembled, none | 23.27 | 23.16 | -0.11 | 3.85 | 96/100 (96.0%) |

- Contrast rows (interaction and leverage): 624 of 700 (89.1%) of their draws covered.
- Per-cell rate rows: 956 of 1000 (95.6%) of their draws covered.
- Every row: 1580 of 1700 (92.9%).
