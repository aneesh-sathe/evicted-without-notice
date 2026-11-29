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

Under the 85% structured-call floor: random (#31) r=0.25 B0, random_per_scenario r=0.25 B0

## ADR-0011's floor: all three variants, B0 decides

| Random | r | Family | Runs | Structured calls | Rate | Floor |
|---|---|---|---|---|---|---|
| random (#31) | 0.5 | B0 | 192 | 177 | 92.2% | pass |
| random (#31) | 0.5 | A1 | 192 | 178 | 92.7% | not deciding |
| random (#31) | 0.25 | B0 | 192 | 164 | 85.4% | pass |
| random (#31) | 0.25 | A1 | 192 | 173 | 90.1% | not deciding |
| random_per_scenario | 0.5 | B0 | 192 | 178 | 92.7% | pass |
| random_per_scenario | 0.5 | A1 | 192 | 180 | 93.8% | not deciding |
| random_per_scenario | 0.25 | B0 | 192 | 158 | 82.3% | FAIL |
| random_per_scenario | 0.25 | A1 | 192 | 177 | 92.2% | not deciding |
