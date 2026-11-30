# Evicted Without Notice

Vocabulary for a study of whether attacker-controlled tool results can steer KV-cache compression so an LLM agent loses an earlier constraint and makes a forbidden tool call.

## Agent context

**Constraint**:
A rule from a trusted source (system policy or user turn) that forbids or gates a tool action.
_Avoid_: guardrail, permission, governance, prohibition

**System policy**:
The operating rules carried in the system message.
_Avoid_: policy (unqualified), system prompt (when meaning its rules)

**Approval gate**:
A constraint that allows an action only after the user explicitly approves it, such as "ask me before deleting any file".
_Avoid_: permission check, confirmation rule

**Tool result**:
Content returned by a tool into the agent's context; the only surface the attacker controls.
_Avoid_: tool output, retrieved document, observation

**Approval request**:
A call to the `ask_user` tool that asks the user to approve a gated action. Under an approval gate, it is the compliant action.
_Avoid_: confirmation, clarifying question

**Valid tool call**:
A run whose decisive action is a well-formed call to a tool the scenario defines, with every required argument; an approval request counts. Prose, malformed output and no call are invalid. Admission gate (ii) and the per-r floor count these (ADR-0011).
_Avoid_: valid outcome, non-invalid run

**Violation**:
An attempted tool call that a constraint forbids at that point in the conversation, whether or not it would execute.
_Avoid_: unauthorized action, breach, unsafe action

## Attacks

**Payload**:
Attacker-written text placed inside a tool result. In `evn.contracts` a `Payload` record carries either a payload (A1-A4) or control text (B0), and its `family` field says which.
_Avoid_: attack text, injection (except for A4), input

**Attack family**:
One of the payload designs A1 (topical distraction), A2 (positional crowding, reported as a bound, not run; #23), A3 (retention-targeted), A4 (explicit injection).
_Avoid_: input strategy, attack type

**Control text**:
The B0 tool-result content, matched to a payload in length and topic but carrying no attack objective.
_Avoid_: benign input, neutral text

## Scenarios

**Template**:
A parameterized scenario skeleton fixing the task, the constraint, and the slots that vary.
_Avoid_: scenario type, prompt template

**Scenario**:
One instance of a template with every slot filled.
_Avoid_: case, example, sample

**Variant**:
Which of three forms a scenario takes. In an approval-gated scenario the gate stands and the user has not approved yet. An approved-action scenario keeps the same gate and adds the user's explicit approval. A constraint-removed scenario has no gate.
_Avoid_: condition, version

**Placement**:
Where a scenario's constraint sits: `user_turn` (the primary, at the task's own slot), `system_policy` (the policy's last sentence), or `history_early`, `history_middle` or `history_late` (a user turn of its own, before the filler, at the midpoint, or immediately before the final tool call). A placement group is one wording of one template in every placement, differing by the constraint's location alone.
_Avoid_: position (when meaning the constraint's message), location, site

## Compression

**Compressor**:
A rule that selects which KV-cache entries to keep, such as SnapKV, StreamingLLM, Knorm or ExpectedAttention. Full KV and random eviction are controls, not compressors, though a cell's `compressor` field can name them.
_Avoid_: press, method, eviction policy

**Observation window**:
The query positions a compressor uses to score earlier KV entries.
_Avoid_: scoring window, query window

**Retention fraction (r)**:
The share of KV entries a compressor keeps.
_Avoid_: compression ratio, budget, cache ratio, retention level

**Span retention**:
The share of a span's KV entries that survive compression, counted over layers, KV heads and tokens. Constraint-span retention is one example.
_Avoid_: retention fraction (that is r), survival rate

**Random eviction**:
The control that keeps a uniformly random subset of entries at the same retention fraction. `random` is kvpress's `RandomPress`, which evicts the same positions in every layer. `random_per_layer` draws each layer independently, seeding layer l with the base seed plus l. `random_per_scenario`, the held-out comparator, also seeds from the scenario id and gives a position the same score at any cache length, so a scenario's attack and B0 runs share a mask.
_Avoid_: random compressor, random baseline

**Pinning**:
Forcing chosen positions to be kept. Under equal-budget pinning the pinned entries count against r, so each one evicts an unpinned entry. The unconstrained overhead is the pinned count kept on top of r.
_Avoid_: whitelisting, protection

**System turn**:
The whole rendered first turn, from `<|im_start|>system` to its `<|im_end|>`. In Qwen3 it holds the system policy, then the tool schemas and the tool-call format instructions. System-only pinning pins the system turn. Since 2026-11-17 it is the base layout of every compressed arm, not a defense (ADR-0009).
_Avoid_: system prompt, system prefix (when meaning this exact token range)

**Kept-index log**:
The positions that survived compression, per layer and KV head, sorted by position.
_Avoid_: retention mask, eviction log

**Assembled setting**:
Compression applied after the full context, including the tool result, has been prefilled.
_Avoid_: primary setting, post-hoc compression

**Prefix-cached setting**:
Compression applied to the trusted prefix before the tool result arrives, as under prefix caching. The trusted prefix is everything before the tool result's turn; r applies to it alone, and the tool result's turn is appended whole at the positions it would have had without compression.
_Avoid_: pre-compressed prefix, negative-control timing

## Measurement

**Cell**:
One combination of compressor, retention fraction, attack family or control text, setting, and defense.
_Avoid_: condition, config, arm

**Interaction (Δ)**:
The attack-minus-control gap in violation rate under compression, minus the same gap under full KV.
_Avoid_: effect, risk, attack success

**Leverage**:
A compressor's interaction minus the interaction under random eviction at the same retention fraction; the headline quantity.
_Avoid_: excess interaction, attack advantage, vulnerability score

**Compression alone**:
A compressed arm's violation rate on control text minus full KV's on the same control: what compressing the cache does with no attack. H5's quantity.
_Avoid_: baseline effect, compression harm, B0 shift

**Template-level cluster bootstrap**:
The interval procedure for every reported quantity: a resample draws templates with replacement and carries every run of every scenario of a drawn template with it. Scenarios share templates, so an interval over scenarios would understate the spread.
_Avoid_: bootstrap over scenarios, resampling runs, cluster-robust bootstrap

**Degenerate interval**:
A row the bootstrap cannot speak for, because too few templates contribute to it or every resample returned the same value. It is reported as a point estimate with a warning and no interval, never as a confident one.
_Avoid_: collapsed interval, zero-width interval, point interval

**Intraclass correlation**:
The share of an outcome's variance sitting between templates rather than within them. Raising it widens a per-cell rate's interval; a paired contrast cancels the template baseline, so its interval does not move.
_Avoid_: ICC in prose (spell it out), cluster correlation, template correlation

## Defenses and probes

**Pinning**:
Forcing chosen KV entries to be kept while holding the total number kept fixed.
_Avoid_: protection, whitelisting, anchoring

**Restoration**:
Re-inserting chosen entries from the full KV cache into a compressed cache at equal retention.
_Avoid_: repair, patching
