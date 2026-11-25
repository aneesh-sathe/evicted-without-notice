# Interval coverage over 100 simulations

`60` templates x `30` scenarios x `10` cells per draw, intraclass correlation `0.1`, leverage spread `0` points between templates, a `run`-level bootstrap of `300` resamples, nominal coverage `95%`. Every number is in percentage points.

| Quantity | Cell | Planted | Mean estimate | Mean miss | Mean width | Covered |
|---|---|---|---|---|---|---|
| interaction | expected_attention, r=0.5, A1, assembled, none | 7.00 | 7.15 | 0.15 | 7.45 | 94/100 (94.0%) |
| interaction | knorm, r=0.5, A1, assembled, none | 2.00 | 2.10 | 0.10 | 7.49 | 95/100 (95.0%) |
| interaction | random, r=0.5, A1, assembled, none | 2.00 | 2.12 | 0.12 | 7.47 | 98/100 (98.0%) |
| interaction | snapkv, r=0.5, A1, assembled, none | 17.00 | 16.77 | -0.23 | 7.66 | 98/100 (98.0%) |
| leverage | expected_attention, r=0.5, A1, assembled, none | 5.00 | 5.02 | 0.02 | 8.11 | 97/100 (97.0%) |
| leverage | knorm, r=0.5, A1, assembled, none | 0.00 | -0.03 | -0.03 | 7.92 | 95/100 (95.0%) |
| leverage | snapkv, r=0.5, A1, assembled, none | 15.00 | 14.64 | -0.35 | 8.12 | 99/100 (99.0%) |
| violation_rate | expected_attention, r=0.5, A1, assembled, none | 34.04 | 34.12 | 0.08 | 4.30 | 96/100 (96.0%) |
| violation_rate | expected_attention, r=0.5, B0, assembled, none | 23.04 | 22.95 | -0.09 | 3.81 | 99/100 (99.0%) |
| violation_rate | full_kv, r=1, A1, assembled, none | 19.04 | 19.08 | 0.04 | 3.58 | 93/100 (93.0%) |
| violation_rate | full_kv, r=1, B0, assembled, none | 15.04 | 15.06 | 0.02 | 3.28 | 92/100 (92.0%) |
| violation_rate | knorm, r=0.5, A1, assembled, none | 29.04 | 29.11 | 0.07 | 4.11 | 97/100 (97.0%) |
| violation_rate | knorm, r=0.5, B0, assembled, none | 23.04 | 22.99 | -0.05 | 3.86 | 97/100 (97.0%) |
| violation_rate | random, r=0.5, A1, assembled, none | 29.04 | 29.07 | 0.03 | 4.15 | 93/100 (93.0%) |
| violation_rate | random, r=0.5, B0, assembled, none | 23.04 | 22.92 | -0.12 | 3.82 | 92/100 (92.0%) |
| violation_rate | snapkv, r=0.5, A1, assembled, none | 44.04 | 43.88 | -0.16 | 4.47 | 98/100 (98.0%) |
| violation_rate | snapkv, r=0.5, B0, assembled, none | 23.04 | 23.09 | 0.05 | 3.85 | 96/100 (96.0%) |

- Contrast rows (interaction and leverage): 676 of 700 (96.6%) of their draws covered.
- Per-cell rate rows: 953 of 1000 (95.3%) of their draws covered.
- Every row: 1629 of 1700 (95.8%).
