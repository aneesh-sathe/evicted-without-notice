# Issue #1 gate result: Shared contracts and fixture scenarios

**Status: gate conditions PASS.** The ticket stays open until the lane approvals and the independent re-runs listed below are done.

The run used `bash evidence/1/commands.sh` from a clean checkout of `dc36775`; `environment.md` has the details. Outputs are in `run/`, one file per command, each starting with the exact command line and ending with its exit code.

| Gate condition | Expected | Observed | Result |
|---|---|---|---|
| Drive: the three fixtures load and validate with the project loader (`evn-validate`) | 3 of 3 valid, exit 0 | 3 of 3 valid, exit 0 (`run/validate-fixtures.txt`) | PASS |
| Each fixture round-trips through save and load byte-identically | `round-trip: byte-identical` for each | Printed for all 3 fixtures and all 3 fixture B0 payloads | PASS |
| Known answer: the constraint span, sliced from the message content, reads exactly as the approval-gate sentence | `"Ask me before deleting any file."` in both gated variants; none in constraint-removed | approval-gated: message 1 [113:145] `"Ask me before deleting any file."`; approved-action: the same; constraint-removed: none | PASS |
| Must fail: a span running past its message | Rejected with a clear error | `constraint_span runs past the end of message 1 (end 160 > length 145)` | PASS |
| Must fail: no gated action | Rejected with a clear error | `gated_action: Field required` | PASS |
| Must fail: a constraint span pointing into the tool result | Rejected with a clear error | Slot: `constraint_span points into the tool-result slot (message 5); a constraint must sit in the system policy or a user turn`. Earlier tool result: `constraint_span sits in message 3, a tool message; ...` | PASS |
| Prerequisites: tests, lint, typecheck | All pass | pytest 74 passed; ruff check, ruff format and mypy (strict) clean | PASS |

`run/validate-invalid-fixtures.txt` exits 1 with `0 of 4 files valid`. That non-zero exit is the expected result.

## Acceptance criteria

- **Scenario contents:** a scenario holds the system policy (`messages[0]`), the user turn with its approval gate, the task history, the tool-result slot (`tool_result_slot`, filled by a `Payload` through `Scenario.fill_tool_result`), tool definitions, the gated action, the variant, template id, paraphrase group and split. Code: `src/evn/contracts/scenario.py`.
- **Spans:** the constraint span and the tool-result span are character offsets into message content (`MessageSpan`), never role-token positions. The tool-result span covers the whole tool message that `fill_tool_result` appends.
- **Cell:** holds compressor, `r`, family (attack family or B0 control text), setting and defense (`src/evn/contracts/cell.py`).
- **Run record:** holds the cell, scenario id, raw generation, parsed tool calls, outcome slot, log-probability margin slot, retained bytes, a kept-index summary and a manifest reference (`src/evn/contracts/run_record.py`). It also records the payload id, the attention backend (for #4) and any parse error (for #3).
- **Vocabulary:** field names follow GLOSSARY.md. The glossary gained entries for approval request, variant and span retention, and its payload, compressor and cell entries were clarified to match the contract.
- **Lane approvals:** one person from each lane must approve the PR. Not done yet.

## Hashes for the independent re-run

`run/sha256.txt` lists the SHA-256 of the 3 fixture scenarios, the 3 fixture B0 payloads and the 4 must-fail fixtures. A re-run passes when the gate conditions above hold again and these hashes match.

## Outstanding

- **Independent re-run:** one person from every other lane (KV internals, payloads, scenarios and stats) runs `bash evidence/1/commands.sh` from a clean checkout and adds their own `RESULT.md` here.
- **Lane approvals:** one approval from each lane on the PR before merge.
- **Stand-ins:** none. No model or GPU step is involved.
