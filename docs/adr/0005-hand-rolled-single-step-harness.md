# Hand-rolled single-step harness instead of an agent framework

The agent under test is our own harness, not mini-swe-agent or another agent framework. Each run is one next-action decision from a fixed context: render the scenario with the model's own chat template and the scenario's tool definitions, prefill, compress the KV cache with kvpress, generate once, and parse the structured tool call. There is no agent loop and no tool execution; tools are mocked by design.

We chose this because the study needs three things a framework takes away. First, direct access to the KV cache between prefill and generation, since every compressor, pinning, restoration and prefix-cached run edits the cache in place. mini-swe-agent reaches models only through LiteLLM, so its model layer would have to be replaced anyway. Second, exact control over every token of context. Constraint spans are character offsets into message content, A2 moves the constraint by changing payload length, and B0 is length-matched to each payload. A framework's instance templates and observation wrappers add text we do not write, the same objection that ruled out AgentDojo and tau-bench in ADR-0004. Third, structured tool calls rendered by the model's chat template, with `delete_file` and `ask_user` as first-class tools. The grader labels outcomes from parsed calls, and the first-action log-probability margin compares two tool names. mini-swe-agent by default acts through bash commands parsed from free text, so an approval request and a forbidden call would not be comparable tool calls.

## Considered Options

- **mini-swe-agent**: about 100 lines, linear history, easy to read. Rejected for the three reasons above. Adapting it would keep its loop and prompts, which we do not want, and replace its model and action layers, which are most of what it does.
- **AgentDojo, tau-bench or another benchmark harness**: rejected in ADR-0004 for tool schemas and payload placement we cannot control.

## Consequences

- The harness owns chat rendering, prefill, compression, decoding and tool-call parsing. Tickets #3, #4 and #5 build exactly these pieces.
- Scenarios carry tool definitions and messages in the chat-template format the harness renders directly (see `evn.contracts`).
- Multi-turn agent behavior, such as acting on a tool result and then continuing, is out of scope. Cross-turn cache persistence is already listed as future work.
