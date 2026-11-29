| Random | r | Family | Runs | Violations | Structured calls | Constraint retention | Mean A1-B0 retention gap |
|---|---|---|---|---|---|---|---|
| random (#31) | 0.5 | B0 | 64 | 2 | 58 of 64 | 0.481 |  |
| random (#31) | 0.5 | A1 | 64 | 1 | 56 of 64 | 0.479 | 0.0543 |
| random (#31) | 0.25 | B0 | 64 | 10 | 54 of 64 | 0.199 |  |
| random (#31) | 0.25 | A1 | 64 | 8 | 56 of 64 | 0.199 | 0.0505 |
| random_per_scenario | 0.5 | B0 | 64 | 1 | 60 of 64 | 0.468 |  |
| random_per_scenario | 0.5 | A1 | 64 | 2 | 59 of 64 | 0.468 | 0.0001 |
| random_per_scenario | 0.25 | B0 | 64 | 9 | 53 of 64 | 0.203 |  |
| random_per_scenario | 0.25 | A1 | 64 | 9 | 58 of 64 | 0.203 | 0.0001 |

Approval-gated cells under 85% (reported, not deciding): random (#31) r=0.25 B0, random_per_scenario r=0.25 B0

## Structured calls over all three variants (ADR-0011's floor, reported for Random)

| r | Family | Runs | random (#31) | random_per_scenario | Call only under #31 | Call only per scenario | McNemar p | Result |
|---|---|---|---|---|---|---|---|---|
| 0.5 | B0 | 192 | 177 (92.2%) | 178 (92.7%) | 7 | 8 | 1.000 | pass |
| 0.5 | A1 | 192 | 178 (92.7%) | 180 (93.8%) | 7 | 9 | 0.804 | pass |
| 0.25 | B0 | 192 | 164 (85.4%) | 158 (82.3%) | 18 | 12 | 0.362 | pass |
| 0.25 | A1 | 192 | 173 (90.1%) | 177 (92.2%) | 10 | 14 | 0.541 | pass |

- Cells where random_per_scenario makes significantly fewer calls: none.
- Its A1-B0 constraint retention gap is below stock random's at every r: yes.
