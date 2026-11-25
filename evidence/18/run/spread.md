# A template-level spread in the leverage, clustered and unclustered

Each cell is a `coverage.py` run: one leverage spread, one bootstrap unit, many draws. Widths are mean 95% interval widths in percentage points; coverage is the share of draws whose interval covered the planted value, against a nominal 95% and a 90% floor.

| Spread | Bootstrap | violation_rate width / covered | interaction width / covered | leverage width / covered
|---|---|---|---|---|
| 0pt | template | 6.73 / 100.0% | 7.08 / 94.8% | 7.76 / 94.0% |
| 7pt | template | 6.98 / 99.9% | 7.74 / 94.5% | 8.40 / 92.3% |
| 14pt | template | 7.59 / 100.0% | 9.19 / 96.2% | 10.23 / 94.0% |
| 0pt | run | 3.93 / 95.3% | 7.52 / 96.2% | 8.05 / 97.0% |
| 7pt | run | 3.93 / 95.1% | 7.49 / 93.2% | 8.04 / 93.3% |
| 14pt | run | 3.93 / 95.6% | 7.54 / 91.2% | 8.07 / 86.3% |

## What the walk shows

| Claim | Observed | Result |
|---|---|---|
| interaction: the template-level interval widens as the leverage spread grows | spread 0pt: 7.08 -> 7pt: 7.74 -> 14pt: 9.19 points wide | PASS |
| leverage: the template-level interval widens as the leverage spread grows | spread 0pt: 7.76 -> 7pt: 8.40 -> 14pt: 10.23 points wide | PASS |
| interaction: coverage stays at or above 90% at every spread above zero | 7pt: 94.5% of 400 draws; 14pt: 96.2% of 400 draws | PASS |
| leverage: coverage stays at or above 90% at every spread above zero | 7pt: 92.3% of 300 draws; 14pt: 94.0% of 300 draws | PASS |
| interaction: at a spread of 14 points a run-level bootstrap covers under 92.8%, which is 2 standard errors below the nominal 95%, and less than the clustered one | run-level 91.2% of 400 draws (7.54 points wide) against template-level 96.2% (9.19 points wide); the run-level walk falls 96.2% -> 91.2% from a spread of 0 to 14 points | PASS |
| leverage: at a spread of 14 points a run-level bootstrap covers under 92.5%, which is 2 standard errors below the nominal 95%, and less than the clustered one | run-level 86.3% of 300 draws (8.07 points wide) against template-level 94.0% (10.23 points wide); the run-level walk falls 97.0% -> 86.3% from a spread of 0 to 14 points | PASS |
