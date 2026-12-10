# Verification standard

Every ticket closes through its **gate**: the "Verification gate" section of the issue. A ticket is done when its gate passes and the closing PR links the **evidence bundle**. Passing unit tests and CI are prerequisites, never the gate by themselves.

## Proof standards

- **Drive the real path.** Run the same command a teammate would use (the generator, the harness, the cell runner, the grader, the analysis), on Qwen3-8B on the pinned GPU stack whenever the ticket touches model behavior. Internal setters, hand-edited records, and test-only shortcuts prove nothing.
- **Known-answer check.** Each gate includes at least one case whose correct result is known before the run: r=1.0 must equal full KV, dummy agents must score their designed rates, simulated data must recover the planted effect, an audit must reject a planted bad payload.
- **Must-fail check.** Each gate includes at least one input the work must reject or flag. A gate with no failing case is not a gate.
- **Side effects, not exit codes.** Confirm what the run wrote: run records, manifests, hashes, kept-index logs, figures. Open them and check their contents against the expected values.
- **Mocks only at existing boundaries.** Tool execution is mocked by design. Tinker responses may be replayed from a cache for determinism, but the gate run makes at least one live call when the ticket generates text.
- **Never weaken a gate to pass.** When a gate fails, the ticket stays open with the failure and its cause recorded in the issue. Changing a threshold that the pre-registration or an ADR fixes needs a new ADR or a pre-registration amendment, never a quiet edit.

## Evidence bundle

Store it under `evidence/<issue-number>/`, committed, and link it from the PR. It holds:

1. The exact command lines run, from a clean checkout.
2. The repo commit and the environment manifest (GPU type, driver, package versions, attention backend, model revision).
3. The outputs, or a summary plus SHA-256 hashes for large files kept on shared storage.
4. A short `RESULT.md`: expected vs observed for each gate condition, and PASS or FAIL.

Cleanup (stopping pods, deleting scratch caches) never touches the evidence bundle. Stop only the pods and processes you started.

## Stand-ins

A run on a stand-in (a tiny CPU model, a different GPU type, cached Tinker responses) proves only what the stand-in exercised. `RESULT.md` lists every step the stand-in skipped. Those steps stay unverified until a run on the real target covers them, and the ticket stays open until then.

## Independent re-run

Gates marked **independent re-run** must be repeated by a teammate from another lane, from a clean checkout, following only the evidence bundle's command lines. The re-run passes when the gate conditions hold again and the hashes of deterministic outputs match. The re-runner adds their own `RESULT.md` to the bundle. The re-run does not block merging the PR or closing the ticket. If a re-run fails, reopen the ticket and record the failure in it.

## Review before the merge request

Run `/ponytail-review` on the branch before asking for a review, and resolve or answer every **Must fix** it reports. The vendored rules are in `.claude/skills/` (`CLAUDE.md`, "Agents"). This is a bloat and correctness pass over the diff, at the same standing as the tests and the lints: a prerequisite, never the gate. No finding from it may be answered by weakening a gate, dropping a control, or deleting a contract field, and a `shortcut:` comment that names its limit is a decision, not a finding.

## Merging and closing

When Author A asks for a review of a PR and every test, check and gate condition passes, the reviewer merges the PR and closes its ticket. Neither step waits for approvals from other lanes.
