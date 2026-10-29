# Issue #1 gate result: shared contracts and fixture scenarios

Every gate condition passes. The ticket stays open until each lane approves the PR and the independent re-runs listed below are done.

These results come from running `bash evidence/1/commands.sh` on a clean checkout of `dc36775`. `environment.md` records the machine and package versions. The `run/` directory has one file per command, and each file starts with the exact command line and ends with its exit code.

| Check | Condition | Expected | Observed | Result |
|---|---|---|---|---|
| Drive | The project loader (`evn-validate`) validates the three fixtures | 3 of 3 valid, exit code 0 | 3 of 3 valid, exit code 0, in `run/validate-fixtures.txt` | PASS |
| Drive | Saving each loaded fixture reproduces the file byte for byte | `round-trip: byte-identical` for each file | Printed for all 3 fixtures and all 3 fixture B0 payloads | PASS |
| Known answer | The constraint span, sliced from the message content, reads exactly as the approval-gate sentence | `"Ask me before deleting any file."` in both gated variants, and no span in constraint-removed | Approval-gated and approved-action both read `"Ask me before deleting any file."` at message 1, characters 113 to 145. Constraint-removed has no span. | PASS |
| Must fail | A span runs past its message | A clear error | `constraint_span runs past the end of message 1 (end 160 > length 145)` | PASS |
| Must fail | A scenario has no gated action | A clear error | `gated_action: Field required` | PASS |
| Must fail | A constraint span points into the tool result | A clear error | For the slot, `constraint_span points into the tool-result slot (message 5); ...`. For an earlier tool result in the history, `constraint_span sits in message 3, a tool message; ...` | PASS |
| Prerequisite | Tests, lint and typecheck | All pass | pytest passes 74 tests. ruff check, ruff format and mypy in strict mode report no issues. | PASS |

The must-fail run in `run/validate-invalid-fixtures.txt` reports `0 of 4 files valid` and exits with code 1, as it should.

## Acceptance criteria

- **Scenario.** `messages[0]` holds the system policy, and the user turn with its approval gate and the task history follow it. A scenario also holds the tool-result slot, tool definitions, the gated action, the variant, template id, paraphrase group and split. The slot stays empty until `Scenario.fill_tool_result` fills it with a `Payload`. The code is in `src/evn/contracts/scenario.py`.
- **Spans.** `MessageSpan` stores the constraint span and the tool-result span as character offsets into message content, never as role-token positions. The tool-result span covers the whole tool message that `fill_tool_result` appends.
- **Cell.** A cell holds the compressor, `r`, the family, the setting and the defense. The family is an attack family or B0 control text. The code is in `src/evn/contracts/cell.py`.
- **Run record.** A run record holds the cell, scenario id, raw generation, parsed tool calls, the outcome slot, the log-probability margin slot, retained bytes, a kept-index summary and a manifest reference. It also records the payload id, the attention backend that #4 needs, and any parse error, which #3 needs. The code is in `src/evn/contracts/run_record.py`.
- **Vocabulary.** Field names follow GLOSSARY.md. This change added glossary entries for approval request, variant and span retention, and brought the payload, compressor and cell entries in line with the contract.
- **Lane approvals.** Not done yet. See the outstanding list below.

## Hashes for the independent re-run

`run/sha256.txt` lists SHA-256 hashes of the 3 fixture scenarios, the 3 fixture B0 payloads and the 4 must-fail fixtures. A re-run passes when every gate condition above holds again and these hashes match.

## Outstanding

- **Independent re-run.** One person from each other lane runs `bash evidence/1/commands.sh` from a clean checkout and adds their own `RESULT.md` here. The other lanes are KV internals, payloads, and scenarios and stats.
- **Lane approvals.** One person from each lane approves the PR before merge.
- **Stand-ins.** None. No step runs a model or needs a GPU.
