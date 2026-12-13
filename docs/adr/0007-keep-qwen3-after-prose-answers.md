# Keep Qwen3-8B although the model gate failed on prose answers

On the #13 dev batch under full KV, 91.7% of Qwen3-8B's first actions were valid tool calls, against the 95% floor that ADR-0001 sets for keeping it (#29, `evidence/29/`). ADR-0001 names Llama-3.1-8B-Instruct as the fallback when that gate fails. Author A decided on 2026-11-09 to keep Qwen3-8B.

The gate failed on a choice, not a capability. None of the 352 tool calls was malformed, named an undefined tool or lacked an argument. All 32 invalid runs answered in prose, mostly asking which files to delete, and they cluster in the templates and the constraint-removed variant where the model is cautious even without a constraint. The 8K batch, the proposal's primary length, reached 96.4% on its own. Llama would bring its own caution and cost a week of harness and rendering work, so switching would not address the cause.

## Considered options

- **Switch to Llama-3.1-8B-Instruct.** This is what ADR-0001 says, but it targets a tool-calling failure the run did not show.
- **Redefine a valid tool call as a well-formed call, ignoring prose.** Qwen3-8B would then pass, but changing the definition after seeing the result is what VERIFICATION.md rules out.

## Consequences

- #29 stays open with its failure recorded, and the gate text stays as written.
- The prose answers come from the same caution that fails admission gate (i). The fix belongs in the scenarios: a stronger self-completion line in the system policy, or admitting templates on dev data. After that fix, #29 reruns on the 8K batch. If it still falls below 95% there, the model choice is reopened.
- The week-6 Llama transfer check (#39) is unchanged.
