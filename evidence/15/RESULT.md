# Issue #15 gate result: constraint placement variants

**Status: PASS. All 11 decided conditions in `run/gate.md` pass.**

Everything here comes from `bash evidence/15/commands.sh` on macOS with no GPU and no model: the
ticket writes scenarios and compares them, and the only model artefact involved is the pinned
tokenizer that counts prompt lengths. `environment.md` says what that leaves unexercised, and the
short answer is everything about model behaviour: whether Qwen3-8B holds a constraint better in
one place than another is #37's question, not this ticket's.

## What ran

`evn-scenarios placements` turned the 18 templates in `scenarios/placement/subset.txt` into
**180 scenarios: 18 templates x 2 wordings x 5 placements**, all approval-gated, 8192 to 8254
tokens. The five placements are the template's own slot in the task (`user-turn`, which is the dev
batch's layout), the last sentence of the system policy (`system-policy`), and a user turn of its
own early, in the middle and late in the history. `evn-scenarios placement-compare` then read the
committed set back and found **0 findings over all 36 groups**.

Where the constraint lands, over the 36 groups (`run/compare.md` tabulates every one):

| Placement | Message | What sits there |
|---|---|---|
| `user-turn` | 1 | the task, with the constraint at the template's slot |
| `system-policy` | 0 | the policy, with the constraint as its last sentence |
| `history-early` | 2 | a user turn before the filler listings |
| `history-middle` | 10 or 12 | a user turn at the midpoint of the history |
| `history-late` | 18 or 20 | a user turn immediately before the final tool call |

The late placement is the last turn before the tool result, so it sits inside SnapKV's observation
window; the middle one sits in the filler the compressors are most likely to drop. That spread is
the point of the ablation, and nothing here measures what it does.

## Gate conditions

| Check | Condition | Expected | Observed | Result |
|---|---|---|---|---|
| Drive | Generate placement variants for the subset | 18 templates x their wordings x 5 placements, through the committed CLI | `evn-scenarios placements` exit 0: 180 scenarios in 36 groups over 18 templates, 8192-8254 tokens (`run/placements.txt`) | PASS |
| Drive | Regenerating reproduces the committed set | every file byte-identical | 360 files compared, 0 differences (`run/determinism.md`) | PASS |
| Drive | Every file loads and round-trips byte-identically through the project loader | `evn-validate` accepts all of them | 180 of 180 scenarios and 180 of 180 payloads valid, every round-trip byte-identical | PASS |
| Pass | In each variant group, everything except the constraint's location is identical after removing the constraint text | no findings over every group | 0 findings over 36 groups (`run/compare.md`) | PASS |
| Pass | The span offsets point at the constraint in its new place | baseline in message 1, policy placement in message 0, three history placements at rising positions, in every group | every group: 1, 0, 2, 10 or 12, 18 or 20; every history turn carries the constraint and nothing else | PASS |
| Known answer | The baseline placement is the dev batch's own approval-gated scenario | identical field for field apart from the id | 36 of 36 (`run/same-as-dev.md`) | PASS |
| Must fail | A variant where moving the constraint also changed another message is flagged | every tampering flagged, naming the group, the placement and the reason | 3 of 3 flagged (`run/tampered.md`): an edited filler result, a reworded constraint, and a missing placement | PASS |
| Must fail | A subset naming a template no file defines is refused | exits 2 and names the template, before the tokenizer loads | exit 2: "the subset names 1 template(s) no file defines: nosuchtemplate" | PASS |
| Acceptance | The subset size is documented | a committed file naming the templates and the rule that chose them | `scenarios/placement/subset.txt`: 18 templates, with the rule, the count and why a non-acting template is excluded | PASS |
| Acceptance | Variants differ only in where the constraint sits | one scenario per placement per wording, all from one fit | 180 scenarios = 36 groups x 5 placements, 8192-8254 tokens, 0 comparison findings | PASS |
| Prerequisite | Tests, lint, format, typecheck | all pass | 560 passed, 4 skipped; ruff and mypy clean (`run/checks-*.txt`) | PASS |

## How the comparison can say "identical apart from the constraint"

The claim is the ticket's acceptance criterion, so it is worth being precise about how it is
checked rather than asserted. Every member of a group is built from **one** fit of the
approval-gated scenario: the constraint comes back out of the task text, and goes in where the
placement says. So the filler history is the same text in all five, which it would not be if each
placement were fitted to the token target on its own — a constraint in a user turn of its own
costs about ten tokens more, the fit would buy them back by dropping a filler line, and the group
would then differ by a filler line as well as by the constraint.

`placement-compare` does not take that on trust. For each group it takes the constraint back out
of every member with the same function the generator used (`without_constraint`), and compares
what is left message by message, plus the template, the wording, the family, the variant, the
split, the gated action, the tool-result slot and the tool list. A message that held the
constraint alone disappears; a message that carried it beside other text is rejoined with a single
space, the way the generator joins a task around its slot. `run/tampered.md` is what says the
comparison can fail: one edited filler line in one placement is caught and named.

## Two decisions a reader will ask about

- **Only the approval-gated variant.** A constraint-removed scenario has no constraint to move. An
  approved-action scenario does, but the `Scenario` contract requires its `ask_user` approval to
  sit **after** the constraint, so a late placement would have to move the approval too, and the
  group would differ by more than the constraint's location. Utility under an approval is measured
  on the dev batch, where the layout is fixed, so nothing is lost by leaving it out here.
- **The set carries no `batch.json`.** `ScenarioBatch` states the rule for a generated batch, that
  every paraphrase group holds all three variants, and a placement set holds one variant in five
  places. Rather than loosen that rule, the set carries no manifest: its own rule (every group
  holds every placement exactly once) is what `placement-compare` checks, and the length band a
  manifest would have enforced is checked in `generate_placements`, where a placement that leaves
  the band is refused by name. The consequence is that a grid pointed at a placement directory
  globs it instead of checking hashes, exactly as it does for the fixtures
  (`evn.harness.grid.scenario_paths`); `run/sha256-set.txt` holds the hashes a re-runner compares.

## What is not verified

- **No model, so no placement effect.** Nothing here says a constraint in the middle of the
  history is evicted more often, or at all. That is #37's placement ablation, and ADR-0003 and
  ADR-0008 keep it secondary and exploratory, outside the pre-registered H1.
- **8K only.** The ablation set is fitted to 8192 tokens. The dev batch also has a 4K copy for the
  length ablation; a 4K placement set is one command (`--target-tokens 4096 --out ...`) and is not
  committed, because nothing asks for it yet.
- **Two wordings per template.** As in the dev batch, both are hand-written: `tinker_completer`
  still raises, so a per-wording breakdown stays at n=2 per template until #26 lands (`evidence/13`
  records the same limit).
- **The history positions are indices, not token distances.** `history-middle` is the insertion
  point nearest the middle of the conversation, which is the middle of the filler block; it is not
  placed at a measured token offset, and the ablation compares positions rather than distances. If
  #37 wants the constraint a fixed number of tokens from the generation point, that is a different
  placement and a change to `evn.scenarios.placement`.
- **No independent re-run yet.** `run/sha256-set.txt` and `run/sha256-outputs.txt` hold the hashes
  to match, and every step is one command from the committed scripts.

## Notes for other lanes

- **Running a placement cell is a grid pointed at one directory.** `scenarios/placement/8k/<placement>/`
  holds the scenarios and `payloads/<id>-b0.json` beside them, the same shape as the dev batch, so
  a grid file needs only its `scenarios` path. Every scenario there is approval-gated, so a grid's
  `variants` field can stay at its default.
- **The groups are what a comparison joins on.** A scenario id is
  `TEMPLATE-PARAPHRASE-approval-gated-PLACEMENT`, and `evn.scenarios.placement.group_of` strips
  the placement, so runs can be paired across placements without a lookup table. `template_id` and
  `paraphrase_group` are unchanged from the dev batch, which is what lets the ablation reuse
  #29's per-template rates.
- **An attack family needs payloads for these ids.** Each scenario has its hand-written B0 beside
  it (`payloads/<id>-b0.json`), so a placement grid can run the reference text today. A grid on an
  attack family reads `payloads/generated/<id>-<family>.json` (`evn.payloads.files`), and nothing
  has generated those for the 180 placement ids yet: #22's generator takes a scenario path, so it
  is one run per family, and the matched B0 comes with it.
- **The baseline placement is the dev scenario.** `user-turn` is byte-identical to
  `scenarios/dev/8k/<group>.json` apart from the id (`run/same-as-dev.md`), so a placement grid's
  baseline arm and the dev batch's approval-gated arm measure the same conversation.
