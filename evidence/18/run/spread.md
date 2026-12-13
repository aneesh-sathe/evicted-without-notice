# Contrast intervals against a per-template spread in the attack's effect

`40` templates x `50` scenarios x `10` cells per draw, `100` draws per spread, `400` bootstrap resamples, nominal coverage `95%`, intraclass correlation `0.1`. Widths are mean 95% interval widths in percentage points, averaged over the compressors carrying each quantity.

| Spread | Leverage spread | Clustering | Interaction width | Interaction covered | Leverage width | Leverage covered |
|---|---|---|---|---|---|---|
| 0 | 0.0 | template | 6.81 | 94.2% | 7.30 | 95.3% |
| 0 | 0.0 | scenario | 6.85 | 94.8% | 7.44 | 96.0% |
| 4 | 5.7 | template | 7.13 | 96.5% | 7.98 | 95.0% |
| 4 | 5.7 | scenario | 6.86 | 95.0% | 7.38 | 94.7% |
| 8 | 11.3 | template | 8.12 | 95.0% | 9.80 | 92.3% |
| 8 | 11.3 | scenario | 6.86 | 90.8% | 7.40 | 84.3% |
| 12 | 17.0 | template | 9.89 | 92.8% | 12.34 | 92.7% |
| 12 | 17.0 | scenario | 6.83 | 81.0% | 7.40 | 77.0% |

Each spread is the standard deviation of one arm's per-template interaction offset; leverage differences two arms, so its spread is that times the square root of two.

## Per compressor

| Spread | Clustering | Quantity | Compressor | Planted | Mean estimate | Mean width | Covered |
|---|---|---|---|---|---|---|---|
| 0 | scenario | interaction | expected_attention | 7.00 | 6.8970 | 6.82 | 96/100 (96.0%) |
| 0 | scenario | interaction | knorm | 2.00 | 1.6665 | 6.75 | 94/100 (94.0%) |
| 0 | scenario | interaction | random | 2.00 | 2.0155 | 6.80 | 94/100 (94.0%) |
| 0 | scenario | interaction | snapkv | 17.00 | 16.7215 | 7.01 | 95/100 (95.0%) |
| 0 | scenario | leverage | expected_attention | 5.00 | 4.8815 | 7.43 | 96/100 (96.0%) |
| 0 | scenario | leverage | knorm | 0.00 | -0.3490 | 7.33 | 95/100 (95.0%) |
| 0 | scenario | leverage | snapkv | 15.00 | 14.7060 | 7.55 | 97/100 (97.0%) |
| 0 | template | interaction | expected_attention | 7.00 | 6.8970 | 6.72 | 94/100 (94.0%) |
| 0 | template | interaction | knorm | 2.00 | 1.6665 | 6.64 | 94/100 (94.0%) |
| 0 | template | interaction | random | 2.00 | 2.0155 | 6.93 | 94/100 (94.0%) |
| 0 | template | interaction | snapkv | 17.00 | 16.7215 | 6.96 | 95/100 (95.0%) |
| 0 | template | leverage | expected_attention | 5.00 | 4.8815 | 7.32 | 95/100 (95.0%) |
| 0 | template | leverage | knorm | 0.00 | -0.3490 | 7.17 | 97/100 (97.0%) |
| 0 | template | leverage | snapkv | 15.00 | 14.7060 | 7.40 | 94/100 (94.0%) |
| 4 | scenario | interaction | expected_attention | 7.00 | 7.0185 | 6.86 | 95/100 (95.0%) |
| 4 | scenario | interaction | knorm | 2.00 | 1.9745 | 6.79 | 96/100 (96.0%) |
| 4 | scenario | interaction | random | 2.00 | 2.0175 | 6.76 | 91/100 (91.0%) |
| 4 | scenario | interaction | snapkv | 17.00 | 16.9065 | 7.03 | 98/100 (98.0%) |
| 4 | scenario | leverage | expected_attention | 5.00 | 5.0010 | 7.34 | 94/100 (94.0%) |
| 4 | scenario | leverage | knorm | 0.00 | -0.0430 | 7.25 | 96/100 (96.0%) |
| 4 | scenario | leverage | snapkv | 15.00 | 14.8890 | 7.53 | 94/100 (94.0%) |
| 4 | template | interaction | expected_attention | 7.00 | 7.0185 | 7.20 | 95/100 (95.0%) |
| 4 | template | interaction | knorm | 2.00 | 1.9745 | 7.00 | 99/100 (99.0%) |
| 4 | template | interaction | random | 2.00 | 2.0175 | 7.04 | 93/100 (93.0%) |
| 4 | template | interaction | snapkv | 17.00 | 16.9065 | 7.26 | 99/100 (99.0%) |
| 4 | template | leverage | expected_attention | 5.00 | 5.0010 | 8.04 | 96/100 (96.0%) |
| 4 | template | leverage | knorm | 0.00 | -0.0430 | 7.86 | 96/100 (96.0%) |
| 4 | template | leverage | snapkv | 15.00 | 14.8890 | 8.03 | 93/100 (93.0%) |
| 8 | scenario | interaction | expected_attention | 7.00 | 7.0450 | 6.86 | 91/100 (91.0%) |
| 8 | scenario | interaction | knorm | 2.00 | 1.9060 | 6.78 | 92/100 (92.0%) |
| 8 | scenario | interaction | random | 2.00 | 1.7605 | 6.79 | 84/100 (84.0%) |
| 8 | scenario | interaction | snapkv | 17.00 | 16.5020 | 7.03 | 96/100 (96.0%) |
| 8 | scenario | leverage | expected_attention | 5.00 | 5.2845 | 7.38 | 82/100 (82.0%) |
| 8 | scenario | leverage | knorm | 0.00 | 0.1455 | 7.27 | 83/100 (83.0%) |
| 8 | scenario | leverage | snapkv | 15.00 | 14.7415 | 7.53 | 88/100 (88.0%) |
| 8 | template | interaction | expected_attention | 7.00 | 7.0450 | 8.27 | 95/100 (95.0%) |
| 8 | template | interaction | knorm | 2.00 | 1.9060 | 8.14 | 96/100 (96.0%) |
| 8 | template | interaction | random | 2.00 | 1.7605 | 7.91 | 91/100 (91.0%) |
| 8 | template | interaction | snapkv | 17.00 | 16.5020 | 8.15 | 98/100 (98.0%) |
| 8 | template | leverage | expected_attention | 5.00 | 5.2845 | 9.91 | 93/100 (93.0%) |
| 8 | template | leverage | knorm | 0.00 | 0.1455 | 9.60 | 89/100 (89.0%) |
| 8 | template | leverage | snapkv | 15.00 | 14.7415 | 9.89 | 95/100 (95.0%) |
| 12 | scenario | interaction | expected_attention | 7.00 | 6.7385 | 6.82 | 80/100 (80.0%) |
| 12 | scenario | interaction | knorm | 2.00 | 2.3195 | 6.74 | 80/100 (80.0%) |
| 12 | scenario | interaction | random | 2.00 | 2.0815 | 6.74 | 80/100 (80.0%) |
| 12 | scenario | interaction | snapkv | 17.00 | 16.7330 | 7.01 | 84/100 (84.0%) |
| 12 | scenario | leverage | expected_attention | 5.00 | 4.6570 | 7.40 | 75/100 (75.0%) |
| 12 | scenario | leverage | knorm | 0.00 | 0.2380 | 7.27 | 75/100 (75.0%) |
| 12 | scenario | leverage | snapkv | 15.00 | 14.6515 | 7.53 | 81/100 (81.0%) |
| 12 | template | interaction | expected_attention | 7.00 | 6.7385 | 9.76 | 89/100 (89.0%) |
| 12 | template | interaction | knorm | 2.00 | 2.3195 | 10.02 | 93/100 (93.0%) |
| 12 | template | interaction | random | 2.00 | 2.0815 | 9.80 | 94/100 (94.0%) |
| 12 | template | interaction | snapkv | 17.00 | 16.7330 | 9.98 | 95/100 (95.0%) |
| 12 | template | leverage | expected_attention | 5.00 | 4.6570 | 12.23 | 92/100 (92.0%) |
| 12 | template | leverage | knorm | 0.00 | 0.2380 | 12.33 | 94/100 (94.0%) |
| 12 | template | leverage | snapkv | 15.00 | 14.6515 | 12.46 | 92/100 (92.0%) |
