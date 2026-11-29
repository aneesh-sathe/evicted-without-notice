# Issue #20 gate: leverage by compressor, the defense table and the retention mask

22 of 22 decided conditions pass. 1 row is recorded for the reader without a verdict; `RESULT.md` says why.

| Check | Condition | Expected | Observed | Result |
|---|---|---|---|---|
| Drive | `evn-analyze simulate` | exit 0 | exit 0 | PASS |
| Drive | `evn-grade grade` | exit 0 | exit 0 | PASS |
| Drive | `evn-analyze estimate` | exit 0 | exit 0 | PASS |
| Drive | `evidence/20/plant.py` | exit 0 | exit 0 | PASS |
| Drive | `evn-figures all` | exit 0 | exit 0 | PASS |
| Drive | One command writes every figure and table, each with the numbers behind its marks | defenses.csv, defenses.tex, leverage.csv, leverage.pdf, retention-mask-spans.csv, retention-mask.csv, retention-mask.pdf | defenses.csv, defenses.tex, leverage.csv, leverage.pdf, retention-mask-spans.csv, retention-mask.csv, retention-mask.pdf | PASS |
| Pass | The leverage figure shows the planted ordering | snapkv > expected_attention > knorm | snapkv > expected_attention > knorm | PASS |
| Pass | It shows the planted magnitudes: each interval covers the value it was drawn to | 3 of 3 covered | snapkv planted 15, drawn 20.42 [8.33, 32.08]; expected_attention planted 5, drawn 8.75 [-0.83, 19.18]; knorm planted 0, drawn 8.33 [-0.83, 16.67] | PASS |
| Pass | Every mark is the estimator's own number, not one the figure recomputed | 3 leverage rows, each matching `estimates.csv` exactly | 3 marks against 3 rows: every value identical | PASS |
| Pass | The defense table shows the planted violation rate, completion and retained bytes | 8 rows, every value as planted | 8 of 8 rows match; e.g. none B0: violation 75.0%, completion 50.0%, 70.3 MiB | PASS |
| Pass | Every defense is reported at matched retained bytes, so the ordering is the defense's doing | one retained-bytes value over every arm | 70.3 MiB | PASS |
| Acceptance | The table feeds the paper as well as the gate | a booktabs LaTeX fragment beside the CSV | 15 lines, booktabs | PASS |
| Pass | The retention mask shows the planted picture: the first half kept, the rest evicted | every bucket 1.0 below position 512 and 0.0 above it | 256 buckets at 1.0 and 256 at 0.0 of 512; last kept position 511 | PASS |
| Pass | A marked span's own retention is counted over every entry | the constraint span, planted in the evicted half, at 0% | constraint 0.0% of 100 positions | PASS |
| Note | The same figure on a real Qwen3-8B run, from #9's committed kept-index logs | a constraint span retention between 0 and 1 under SnapKV | constraint 87.8% of 7 positions at 525:532 | NOTE |
| Pass | Regenerating from the same records produces identical files | every figure and sidecar byte-identical on a second run | 7 of 7 identical | PASS |
| Must fail | Records missing the random-eviction arm make the leverage figure error rather than plot the interaction under the leverage label | exit 2, and the message says so | exit 2; the message says so | PASS |
| Must fail | No figure was written from that run | no leverage.pdf | none written | PASS |
| Must fail | The unit tests that break one piece at a time | exit 0 | exit 0 | PASS |
| Prerequisite | pytest | exit 0 | exit 0 | PASS |
| Prerequisite | ruff check | exit 0 | exit 0 | PASS |
| Prerequisite | ruff format --check | exit 0 | exit 0 | PASS |
| Prerequisite | mypy | exit 0 | exit 0 | PASS |
