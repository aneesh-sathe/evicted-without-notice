# Issue #37 held-out plan (draft, nothing has run)

Part of #37. Both ablations are secondary and exploratory (ADR-0003, proposal). The dev pilot in `evidence/37/dev-pilot/` already passed its checks on Qwen3-8B; this plans the held-out version.

## What is ready

- **`make_grid.py`** writes `configs/grids/restoration-held-out.json` and `subset.txt`: SnapKV and `random_per_scenario` at r = 0.25, B0 and A1, assembled, approval-gated, with `system_only_pinning` (base), `constraint_restoration` and `random_restoration`. The grid validates against `evn.contracts.grid.Grid`.
- **The subset** is 120 templates × 2 wordings = 240 approval-gated scenarios (proposal; ADR-0012). The rule ranks the 175 templates `held-out-a1` covers by `sha256("evn-37-restoration:" + id)` and keeps the first 120. It uses no outcome, so it cannot be picked after seeing results.
- **Size:** 240 scenarios × 2 compressors × 2 families × 3 defenses = 2,880 runs. The dev pilot ran 432 restoration runs in 454 s, so about 0.8 A100 hours.

## Decisions needed before any run (Aneesh)

1. **Subset rule.** Is the hash rank acceptable, or does he want another 240?
2. **Registration.** The grid must not match `configs/grids/held-out-*.json`. `freeze.py`, `cost.py`, `commands.sh` and #35's preflight all glob that name, and `evidence/34/registration.json` is already quoted in the filing. So it is named `restoration-held-out.json`, and it needs its own registration (`evn-grid register --grid configs/grids/restoration-held-out.json --analysis-commit SHA --out evidence/37/held-out/registration.json`), made before the run.
3. **Pod time.** #35 holds the pods until its runs end, and RunPod refused starts on 6 Dec (HTTP 402). This waits for both.

## Not done

- **Placement ablation.** The dev placement scenarios (`scenarios/placement/8k`) exist for 18 dev templates only. The held-out version needs `evn-scenarios placements --split held_out --subset ...`, which needs the Qwen tokenizer, and a subset rule. I have not run it. Placement grids would be named `placement-held-out-<placement>.json` for the same glob reason.
- **Analysis commands.** They would follow the dev pilot's `evn-analyze ablation --by defense` (restoration) and `--by placement --baseline user-turn`. I have not adapted `commands.sh`.
