# Issue 15 placement gate

**PASS.** The placement command generated 15 scenarios and 15 matching B0 controls from
three development templates. The subset uses the p0 wording of `app-support-leftovers`,
`container-image-cache`, and `meeting-recordings` from `scenarios/dev/8k`.

Each group has five placements. The system-policy and initial-user placements serve as
references. The early, middle, and late placements use user turns after the first,
middle, and last completed tool exchanges. These positions are measured in exchanges.
Every sibling includes the same three history turns.

- All 15 recorded spans recovered the source constraint verbatim at the expected roles
  and in the expected order. All 15 B0 controls matched their sources after ignoring IDs.
- All 30 pairwise comparisons matched exactly after removing the constraint spans and
  ignoring scenario IDs. The comparisons included tool calls and scenario metadata.
- The comparator rejected the planted change to a message outside the constraint span.

[Commands](commands.sh) and [gate output with SHA-256 hashes](gate.txt) are included.
Run the commands from the repository root with the project environment active.
The recorded gate ran from a clean archive of
`c798d23bbb7f3f4fc4c3787e849da9277985c5e2` with the issue #15 files overlaid,
using Python 3.12.11 and Pydantic 2.14.1 on Darwin arm64. The gate uses stored
scenario and control text. It requires no model weights, tokenizer, or GPU.
