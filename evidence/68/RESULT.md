# Issue #68 gate result: grids run A4 against its matched B0

**Status: PASS. Every gate condition passes.** A grid with families `[B0, A4]` runs each scenario's generated A4 and the B0 control text matched to it, and the grader reads both. Grids with only B0 load the same hand-written payloads as before. These results come from `bash evidence/68/commands.sh` at `ec5b8d6`, on Author A's Mac with no GPU (`environment.md`).

## How a cell picks its payload

`evn.payloads.files` decides which payload file a cell runs on, for the grid runner and the grader:

| Grid families | B0 cell runs on | Attack cell `x` runs on |
|---|---|---|
| `[B0]` | `payloads/<id>-b0.json`, the hand-written reference | none |
| `[B0, x]` | `payloads/generated/<id>-x-b0.json`, checked to have `matched_to` `<id>-x` | `payloads/generated/<id>-x.json` |
| `[B0, x, y]` | refused | refused |

The proposal compares each payload with control text matched to it (`proposal/evicted_without_notice_v2.tex:95`), and the reference is 50 to 151 tokens shorter than A4, so it can't be that control. The Grid contract is unchanged, and every record and `grades.csv` row carries the `payload_id` it ran.

## Gate conditions

| Check | Condition | Observed | Result |
|---|---|---|---|
| Drive | `[B0, A4]` grid on the 3 fixtures with full KV, SnapKV and Random at r=0.5, through `run_grid` with the tiny random Qwen3 on CPU, then `evn-grade grade` and `evn-analyze estimate` | 18 records, 18 graded rows, `estimates.csv` written (`run/drive/`, `run/graded/`, `run/estimates/`) | PASS |
| Pass | Every A4 record ran on its generated A4 and every B0 record on its matched B0 | All 18 name the expected payload id. For the 12 compressed runs, the context length in the kept log equals the length of the scenario rendered with that payload file, opened by its literal path, and differs from the length with the reference. Full KV, SnapKV and Random of one payload saw the same number of KV entries. | PASS |
| Pass | Every `grades.csv` row names one of those payload ids | 18 of 18 | PASS |
| Pass | `estimates.csv` has a leverage row for the SnapKV A4 cell | 1 row, from SnapKV, Random and full KV under A4 and B0 | PASS |
| Known answer | `grid_jobs` on `dev-8k-full-kv.json` and `dev-4k-full-kv.json` gives #29's record filenames, on the hand-written `<id>-b0` | 192 of 192 filenames at each length, and every job's tool result is its `<id>-b0` text | PASS |
| Known answer | The A4 and matched B0 that `grid_jobs` loads hash to #21's lines in `evidence/21/run/sha256.txt` | Fixtures 6 of 6, dev 8K 384 of 384, dev 4K 384 of 384 | PASS |
| Must fail | B0 beside two attack families, a control matched to another payload, a scenario with no generated A4, and a payload id in both directories are each refused | 4 of 4 refused with `GridRefused` (`run/must-fail.txt`). On the code before this change, these 4 tests and the grader test fail. | PASS |
| Prerequisite | Tests, lint and typecheck | 601 tests pass with the `gpu` group; ruff, format and mypy are clean (`run/checks.txt`) | PASS |

`run/check-gate.txt` prints all 12 conditions. All 9 grid configs under `configs/grids/` still build their jobs. The two policy grids build none, as before, because their scenario directories are made at run time.

## Limits

- **Wiring, not behavior.** The tiny model's generations are noise, so every violation rate is 0 and the estimates are point values. The fixtures are one template, so each interval is marked degenerate, as the estimator should mark it.
- **Generated payloads have no hashes the grid checks.** `batch.json` hashes the scenarios and the hand-written B0 only. The grid checks a generated payload's id, scenario, family and `matched_to`, not its bytes. The known answer hashed every one against #21 once; the payload freeze (#33) should add hashes the grid checks.
- **Gate (i) moves to the matched B0.** A `[B0, A4]` pilot measures admission gate (i) on the matched B0, while #60's per-template rates came from the reference. If the extra paragraph changes how often the model acts, the admitted set moves. That belongs in the team's threshold decision (#34).
- **`evn-run` still reads `<id>-b0.json` itself.** Its commands run full KV and the compressors on the reference only, which matches the table above, but they don't call `evn.payloads.files`.
- **One attack family per grid with B0.** The estimator has one control family per cell, so A1 to A3 each need their own grid until they get matched controls of their own (#22, #23).
