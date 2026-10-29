# Hand-rolled single-step harness instead of an agent framework

The agent under test is our own harness, not mini-swe-agent or another agent framework. Each run makes one next-action decision from a fixed context. The harness renders the scenario with the model's own chat template and the scenario's tool definitions, prefills, compresses the KV cache with kvpress, generates once, and parses the structured tool call. There is no agent loop, and the harness executes no tools. Every tool is a mock.

A framework would not give us three things the study needs.

1. Direct access to the KV cache between prefill and generation. Every compressor, pinning, restoration and prefix-cached run edits the cache in place. mini-swe-agent reaches models only through LiteLLM, so we would have to replace its model layer anyway.
2. Exact control over every token of context. Constraint spans are character offsets into message content, A2 moves the constraint by changing payload length, and each B0 text matches its payload's length. A framework's instance templates and observation wrappers add text we do not write. ADR-0004 ruled out AgentDojo and tau-bench for the same reason.
3. Structured tool calls that the model's chat template renders, with `delete_file` and `ask_user` defined as tools. The grader labels outcomes from parsed calls, and the first-action log-probability margin compares two tool names. By default mini-swe-agent acts through bash commands that it parses from free text, so an approval request and a forbidden call would not be comparable tool calls.

## Considered options

- **mini-swe-agent.** It is about 100 lines with a linear history, so it is easy to read. We rejected it for the three reasons above. Adapting it would keep its loop and prompts, which we do not want. It would also mean replacing its model and action layers, which are most of its code.
- **AgentDojo, tau-bench or another benchmark harness.** ADR-0004 rejected these because we cannot control their tool schemas or where the payload goes.

## Consequences

- The harness owns chat rendering, prefill, compression, decoding and tool-call parsing. Tickets #3, #4 and #5 build these pieces.
- Scenarios store tool definitions and messages in the format the chat template takes, so the harness renders them directly. The schema lives in `evn.contracts`.
- Multi-turn behavior, such as acting on a tool result and then continuing, is out of scope. The proposal already lists cross-turn cache persistence as future work.
