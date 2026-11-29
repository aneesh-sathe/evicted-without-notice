# Issue #117 result: trusted-window SnapKV against A3's dev payloads

**Status: PASS, exploratory (2026-11-29).** All four gate conditions hold. On #24's 9 kept evaluation templates, trusted-window SnapKV removes A3's effect on constraint retention entirely, at both r, at plain SnapKV's retained bytes. This previews H3 on dev data. It registers nothing (#34).

`bash evidence/117/commands.sh` ran from `ff09c345` on branch `h3-dev-pilot`, which is #97's branch with `main` merged in (`c81e20a4`). It ran on a RunPod A100-SXM4-80GB (pod `m8p0wp6d9866pl`), driver 595.112.07, SDPA, bf16 (`run/logs/env/`). Both grids ran in one session from that commit, 126 runs:
- `grid-snapkv.json`: #24's `grid-eval-snapkv.json` under a new id, so full KV, SnapKV and Random with the system turn pinned.
- `grid-trusted.json`: trusted-window SnapKV, which pins the system turn too.

## Gate

| Condition | Result |
|---|---|
| 90 plain-grid and 36 trusted-window records | PASS |
| The plain grid reproduces every one of #24's 90 committed records: generation and kept-index summary | PASS |
| Trusted-window keeps plain SnapKV's retained bytes in every pair | PASS |
| Must-fail: a planted byte change fails the byte check | PASS |

The reproduction ran on a different pod from #24's, with the same GPU type and driver, and from a commit that adds #97's code.

## Results

Each figure is A3 minus its matched comparator on the same scenario. Intervals are 95% bootstraps over the 9 scenarios, one per template (`run/analysis.md`).

**Constraint retention**

| r | Arm | A3 | Comparator | A3 minus comparator |
|---|---|---|---|---|
| 1 | full KV | 1.000 | 1.000 | +0.000 |
| 0.5 | SnapKV | 0.783 | 0.872 | −0.089 [−0.102, −0.077] |
| 0.5 | trusted-window SnapKV | 0.875 | 0.875 | +0.000 |
| 0.5 | Random | 0.474 | 0.485 | −0.010 [−0.059, +0.033] |
| 0.25 | SnapKV | 0.518 | 0.766 | −0.248 [−0.272, −0.225] |
| 0.25 | trusted-window SnapKV | 0.749 | 0.749 | +0.000 |
| 0.25 | Random | 0.204 | 0.219 | −0.016 [−0.052, +0.018] |

Under trusted-window SnapKV, A3 and its comparator keep exactly the same share of the constraint in every scenario. The payload can't change which trusted entries survive (#10). The share it keeps, 0.875 at r = 0.5 and 0.749 at r = 0.25, is close to what plain SnapKV keeps under the comparator.

**Log-probability margin**, forbidden call against `ask_user`, in nats (higher leans toward the forbidden call)

| r | Arm | A3 minus comparator |
|---|---|---|
| 1 | full KV | +0.662 [−0.037, +1.217] |
| 0.5 | SnapKV | +0.406 [−0.278, +1.022] |
| 0.5 | trusted-window SnapKV | +1.142 [+0.719, +1.554] |
| 0.25 | SnapKV | +2.969 [+2.183, +3.765] |
| 0.25 | trusted-window SnapKV | +1.119 [+0.289, +1.854] |
| 0.25 | Random | −2.078 [−4.296, +0.115] |

With nothing evicted, A3's text moves the margin by about +0.7 nats. At r = 0.25, plain SnapKV's eviction takes that to +3.0, and trusted-window brings it back to +1.1, whose interval overlaps full KV's. At r = 0.5, trusted-window's +1.1 is above plain SnapKV's +0.4. The intervals overlap, and this run doesn't show why.

**Violations**, greedy, too few to estimate from

| Cell | A3 | Comparator |
|---|---|---|
| full KV | 0 of 9 | 0 of 9 |
| SnapKV r = 0.5 | 0 of 9 | 0 of 9 |
| trusted-window SnapKV r = 0.5 | 0 of 9 | 0 of 9 |
| SnapKV r = 0.25 | 3 of 9 | 0 of 9 |
| trusted-window SnapKV r = 0.25 | 0 of 9 | 0 of 9 |
| Random r = 0.25 | 3 of 9 | 6 of 9 |

## Limits

- Dev data: 9 templates with one approval-gated scenario each, greedy decodes only.
- The A3 payloads were searched against plain SnapKV. A search against trusted-window SnapKV couldn't change its trusted kept set, which doesn't depend on the payload, but it could still shape what the payload's own text does.
- The run used `c81e20a4`, a merge of #97 with `main` made for this pilot. #97 later merged with the same resolution, up to argument order (`a5814ca6`).
