# Coverage and false positives over 1000 replicates per configuration

Drawn on the logit scale, graded by `evn.grader.grade`, read by `evn.analysis.inference`. Nominal coverage 95%, the gate's band 93% to 97%. Estimates and intervals are in log odds.

## Interval coverage

| Configuration | Cell | Planted | Mean estimate | Mean miss | Mean width | Covered | Sign flip |
|---|---|---|---|---|---|---|---|
| base2-null | knorm | 0.000 | 0.016 | 0.016 | 2.832 | 955/1000 (95.5%) | 39% |
| base2-null | snapkv | 0.000 | -0.005 | -0.005 | 2.819 | 970/1000 (97.0%) | 39% |
| base2-non_null | knorm | 0.000 | 0.016 | 0.016 | 2.833 | 955/1000 (95.5%) | 39% |
| base2-non_null | snapkv | 0.693 | 0.697 | 0.004 | 2.643 | 961/1000 (96.1%) | 9% |
| base10-null | knorm | 0.000 | 0.015 | 0.015 | 1.402 | 960/1000 (96.0%) | 0% |
| base10-null | snapkv | 0.000 | -0.004 | -0.004 | 1.400 | 956/1000 (95.6%) | 0% |
| base10-non_null | knorm | 0.000 | 0.015 | 0.015 | 1.402 | 960/1000 (96.0%) | 0% |
| base10-non_null | snapkv | 0.693 | 0.671 | -0.022 | 1.346 | 951/1000 (95.1%) | 0% |

## False positives after the multiplicity procedure

A replicate counts once if the procedure claimed any confirmatory cell. Under the null configurations that share is the family-wise error rate.

| Configuration | Effect | Replicates | Claimed | Rate | 95% Wilson interval |
|---|---|---|---|---|---|
| base2-null | null | 1000 | 29 | 2.9% | [2.0%, 4.1%] |
| base2-non_null | non_null | 1000 | 192 | 19.2% | [16.9%, 21.8%] |
| base10-null | null | 1000 | 44 | 4.4% | [3.3%, 5.9%] |
| base10-non_null | non_null | 1000 | 508 | 50.8% | [47.7%, 53.9%] |

- Coverage rows outside the band: 0 of 8.
- Null configurations whose claimed share exceeds 5%: 0 of 2.
