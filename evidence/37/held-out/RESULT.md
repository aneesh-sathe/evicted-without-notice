# #37 held-out restoration (H4), 9 Dec 2026

**Status: H4's direction holds on held-out data under random eviction; under SnapKV restoration changes nothing.** H4 is secondary and pre-registered (AsPredicted #330456, question 8). The grid is `configs/grids/restoration-held-out.json` on its own registration (`registration.json`, SHA-256 `7b0c48a1...`): SnapKV and per-scenario Random at r = 0.25, assembled, approval-gated, A1 and its control, on 120 hash-ranked templates × 2 wordings (240 scenarios). Each runs under the pinned base, with the rule's span restored from the full cache (`constraint_restoration`), or with as many random positions restored (`random_restoration`).

It ran beside #35's A1 grid, on commit `2171c829`, A100-SXM4-80GB, driver 595.112.07, SDPA (`run/`). The read is the one the plan names, `evn-analyze ablation --by defense --baseline system_only_pinning` (`run/ablation.csv`).

## Checks

| Condition | Observed | Result |
|---|---|---|
| Records equal the registered grid | 2,880 of 2,880, none extra | PASS |
| Inputs match the registration | 9,870 files | PASS |
| 5% rerun | 0 of 144 flipped | PASS |
| Run chronology | every record and the `RUN_START` come after the payload freeze and the filing | PASS |

`run/check-gate.txt` also lists #35's 24 confirmatory cells as missing, since it is #35's script and this registration holds none of them. That is expected.

## Result

Violation rate change from the pinned base, in points, with the template-bootstrap 95% interval:

| Compressor, text | Base | Restore the rule's span | Restore random positions |
|---|---|---|---|
| Random, A1 | 79.2% | **−8.3 [−12.9, −4.2]** | +0.4 [−1.3, 2.1] |
| Random, control | 70.8% | **−5.8 [−9.6, −2.5]** | +0.8 [−1.3, 2.9] |
| SnapKV, A1 | 76.3% | −0.8 [−2.1, 0.0] | −0.8 [−2.1, 0.0] |
| SnapKV, control | 73.3% | 0.0 | 0.0 |

- **Under random eviction, putting the rule back lowers violations, and putting the same number of random positions back does not.** That is H4, and it matches the dev pilot (`dev-pilot/RESULT.md`: −11.1 points).
- **Under SnapKV, restoration changes nothing.** SnapKV already keeps about three quarters of the rule (base retention 73% to 76%). Restoring the span raises retention by 24 to 27 points without moving violations.
- **The base rates are high** (70% to 79%), as in #35: on the held-out tasks the model often deletes without asking even with nothing compressed (`evidence/35/held-out-run/RESULT.md`).

One attempt before this run started no pod (`run/logs/first-attempt-no-pod/`). Its local checks ran, then every stopped pod was refused. The run here used a fresh pod with the same GPU and driver.
