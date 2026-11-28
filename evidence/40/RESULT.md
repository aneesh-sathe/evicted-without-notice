# CPU reproduction rehearsal for #40

`bash evidence/40/commands.sh NEW_DIRECTORY` drives the release command using
6,144 committed dev-pilot records from [#31](../31/RESULT.md), the 8K dev scenarios,
and the SnapKV case-study log from [#9](../9/RESULT.md). The original records were
generated on Qwen3-8B on an A100. The reproduction itself used no GPU and ran against
main at `8b8e3cd5` with this change applied, on macOS arm64, Python 3.12.11,
Matplotlib 3.11.2, NumPy 2.5.4 and Pydantic 2.14.1.

| Check | Observed | Status |
|---|---|---|
| Verify the frozen input inventory | 7,298 input digests matched on both runs | PASS |
| Regenerate figures and tables and compare their hashes | All seven output digests matched the [first run](pilot.SHA256SUMS). The output included 12 leverage cells, 32 defense-table rows and the case-study mask with its marked constraint span. | PASS |
| Omit one run-record file | The command named the missing record, exited 2, and created no output directory | PASS |

The complete held-out run records, final publication hashes, results tag, team circulation,
and independent reruns are pending. The reference hashes here come from the dev-pilot rehearsal.

The full CPU suite passed with 748 tests and four skips. Ruff and mypy passed.
