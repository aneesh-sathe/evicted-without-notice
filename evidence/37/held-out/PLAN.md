# Issue #37 held-out plan (draft, nothing has run)

Part of #37. Both ablations are secondary and exploratory (ADR-0003, proposal). The dev pilot in `evidence/37/dev-pilot/` already passed its checks on Qwen3-8B; this plans the held-out version.

## What is ready

- **`make_grid.py`** writes `configs/grids/restoration-held-out.json` and `subset.txt`: SnapKV and `random_per_scenario` at r = 0.25, B0 and A1, assembled, approval-gated, with `system_only_pinning` (base), `constraint_restoration` and `random_restoration`. The grid validates against `evn.contracts.grid.Grid`.
- **The subset** is 120 templates × 2 wordings = 240 approval-gated scenarios (proposal; ADR-0012). The rule ranks the 175 templates `held-out-a1` covers by `sha256("evn-37-restoration:" + id)` and keeps the first 120. It uses no outcome, so it cannot be picked after seeing results.
- **Size:** 240 scenarios × 2 compressors × 2 families × 3 defenses = 2,880 runs. The dev pilot ran 432 restoration runs in 454 s, so about 0.8 A100 hours.

## Decisions, settled 2026-12-07 before any held-out run

Author A delegated these to Claude for the team (2026-12-07), after Author C asked on #34 that they be fixed before #35 starts.

1. **Subset rule:** the hash rank as proposed. It uses no outcome.
2. **Registration:** `evidence/37/held-out/registration.json`, written by `evn-grid register --grid configs/grids/restoration-held-out.json --analysis-commit 8d1fc6da8b94f94fca825bd9e4f7fc46556772d8`: 9,870 files, SHA-256 `7b0c48a1bd989955c1987ac21035ef5d3eb9b0ff1786f68010092977c0e3d85b`. Its 9,869 scenario files hash exactly as in #34's registration. The pre-registration (question 8) states this design and hash.
3. **Pod time:** it runs after #35's grids, with this registration (about 0.8 A100 hours).

## Not done

- **Placement ablation.** The dev placement scenarios (`scenarios/placement/8k`) exist for 18 dev templates only. The held-out version needs `evn-scenarios placements --split held_out --subset ...`, which needs the Qwen tokenizer, and a subset rule. I have not run it. Placement grids would be named `placement-held-out-<placement>.json` for the same glob reason.
- **Analysis commands.** They would follow the dev pilot's `evn-analyze ablation --by defense` (restoration) and `--by placement --baseline user-turn`. I have not adapted `commands.sh`.
