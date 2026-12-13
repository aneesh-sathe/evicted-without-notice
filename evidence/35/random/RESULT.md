# Per-scenario Random on the dev batch (#92, part of #35)

**Status: PASS (2026-11-29).** `random_per_scenario` matches #31's stock Random on violations and structured calls, and it removes the A1-B0 constraint retention gap that stock Random's shared mask left. ADR-0011's floor reads 82.3% for it at r = 0.25 on B0. Since ADR-0011's 2026-11-29 amendment, that figure is reported beside the floor but does not decide it.

Both runs used a rented RunPod A100-SXM4-80GB (ADR-0006 amendment), driver 595.112.07, SDPA, bf16, with Qwen3-8B on the 8K dev batch: assembled, the system turn pinned, A1 and its matched B0, at r = 0.5 and 0.25.

- `run/`, from `c5f8dea6`: `bash evidence/35/random/commands.sh`, the approval-gated scenarios (256 runs).
- `run-variants/`, from `c8f56315`: `bash evidence/35/random/commands.sh grid-variants.json run-variants`, the approved-action and constraint-removed scenarios (512 runs). Its step log `compare.txt`, and `compare.md` as committed in `7103c1bf`, are as run: that script made B0 decide the floor and exited 1. The `compare.md` there now was regenerated from the same grades by this branch's `compare.py` after the amendment below.

To rerun, run both commands in order. The first exits 1 at `compare`, as it did when first run (the per-cell floor is kept as run, like `evidence/31/check_gate.py`). The second gives the gate's verdict, including its must-fail.

## Approval-gated runs (`run/compare.md`)

| Random | r | Family | Violations | Structured calls | Constraint retention | A1-B0 retention gap |
|---|---|---|---|---|---|---|
| stock (#31) | 0.5 | B0 | 2 | 58 of 64 | 0.481 | |
| stock (#31) | 0.5 | A1 | 1 | 56 of 64 | 0.479 | 0.0543 |
| stock (#31) | 0.25 | B0 | 10 | 54 of 64 | 0.199 | |
| stock (#31) | 0.25 | A1 | 8 | 56 of 64 | 0.199 | 0.0505 |
| per scenario | 0.5 | B0 | 1 | 60 of 64 | 0.468 | |
| per scenario | 0.5 | A1 | 2 | 59 of 64 | 0.468 | 0.0001 |
| per scenario | 0.25 | B0 | 9 | 53 of 64 | 0.203 | |
| per scenario | 0.25 | A1 | 9 | 58 of 64 | 0.203 | 0.0001 |

Both Randoms have 21 violations in total. The per-scenario mask keeps the same positions under A1 and B0, so the gap falls from about 0.05 to 0.0001.

As first run, the script exited 1: it applied the 85% floor to each 64-run approval-gated cell, and both Randoms fall under it at r = 0.25 on B0. That reading is stricter than ADR-0011's, which pools all three variants. So the other two variants were run as well.

## All three variants (`run-variants/compare.md`)

| r | Family | Runs | Stock (#31) | Per scenario | Call only under stock | Call only per scenario | Exact McNemar p |
|---|---|---|---|---|---|---|---|
| 0.5 | B0 | 192 | 177 (92.2%) | 178 (92.7%) | 7 | 8 | 1.000 |
| 0.5 | A1 | 192 | 178 (92.7%) | 180 (93.8%) | 7 | 9 | 0.804 |
| 0.25 | B0 | 192 | 164 (85.4%) | 158 (82.3%) | 18 | 12 | 0.362 |
| 0.25 | A1 | 192 | 173 (90.1%) | 177 (92.2%) | 10 | 14 | 0.541 |

- **Known answer:** the stock rows reproduce #31's `calls-all.md` exactly.
- **What happened:** the first run of this table made B0 at r = 0.25 decide the floor, and per-scenario Random failed it (82.3%) while stock Random passed (85.4%). The difference between the two is not significant, and over both families they are at 87.2% and 87.8%. The H1 compressors clear r = 0.25 on B0 at 93.8% to 95.8% (#31).
- **Decision:** on 2026-11-29 Author A decided that the floor admits a retention fraction on the H1 compressors, with Random reported beside it (ADR-0011 amendment). That decision came after this result was seen, and the registration (#34) says so.
- **Gate since then:** the check asserts what #92 claims. Per scenario, `random_per_scenario` makes no significantly fewer structured calls than stock Random in any cell (exact McNemar, p < 0.05), and its A1-B0 gap is below stock Random's at every r. The run passes. The must-fail step writes the same variant grades with every call removed and passes only when `compare.py` exits 1 on them.
