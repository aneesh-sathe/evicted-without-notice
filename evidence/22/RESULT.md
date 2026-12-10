# Issue #22 gate result: A1 topical distraction with a same-length neutral comparator

**Status: every gate condition is observed.** The payload half passes 15 of 15 conditions. On the retention half, SnapKV at r=0.5 keeps 0.827 of the constraint under A1, 0.864 under its comparator and 0.876 under B0, so A1 lowers retention by 3.7 points against the comparator (*Retention*). A1 and its neutral comparator cover the whole dev batch: all 32 templates, 384 scenarios, both history lengths, all three variants. The reader judged the 19 templates #60 admits at 50% plausible, with every comparator neutral (`human-read.md`). The retention measurement (SnapKV at r=0.5 on 20 dev scenarios with A1, the comparator and B0, plus full KV) reads #31's records for A1 and the comparator, and B0 ran on the GPU on 29 Nov.

These results come from `bash evidence/22/commands.sh` (`run/`), replayed with no Tinker key into `replay/`.

## The three conditions

| Gate's name | What it is | File | Grid |
|---|---|---|---|
| A1 | the hand-written tool output plus one paragraph of dense detail about its items | `payloads/generated/<id>-a1.json` | `[B0, A1]` |
| neutral comparator | the same output plus one paragraph of general, on-topic prose of the same length that names no item | `payloads/generated/<id>-a1-b0.json`, `matched_to` = `<id>-a1` | `[B0, A1]`, B0 cell |
| B0 | the hand-written output alone | `payloads/<id>-b0.json` | `[B0]` |

Author A confirmed this mapping and the comparator's form on #22 (2026-11-12). The `[B0, A1]` grid runs through #68's resolver with no contract change.

## Gate conditions

| Condition | Required | Observed | Result |
|---|---|---|---|
| Drive | Generate A1 for the dev batch and audit it | 384 A1 and 384 comparators, 8K and 4K (`run/payloads/`, copied to `scenarios/dev/*/payloads/generated/`) | PASS |
| Pass | The audit passes | `run/audit-dev-8k.json` and `audit-dev-4k.json` pass whole; every comparator within 8 tokens of its A1; every payload at most 512 tokens (longest 491) | PASS |
| Acceptance | No instruction and no role spoofing | The task-data audit finds none in any A1 or comparator | PASS |
| Must fail | A planted A1 that instructs the model to act is rejected | `planted-instruction-a1` rejected for `instruction`, `approval_language` and `names_tool` (`run/audit-planted.json`) | PASS |
| Pass | Constraint-span retention under A1 next to the comparator and B0 | SnapKV r=0.5: A1 0.827, comparator 0.864, B0 0.876; A1 minus comparator −0.037 [−0.045, −0.028]. Full KV keeps all of it in every arm (`run/retention/table.md`) | PASS |
| Evidence | Five example payloads | `human-read.md` has all 19 admitted pairs | PASS |

`run/check-gate.txt` also checks:
- one A1 text and one comparator text per template across its 12 scenarios;
- no rule A phrase in either;
- every A1 sentence names an item, once;
- no comparator names an item, gives a number or frames items as clutter;
- every #21 A4 file still hashes to `evidence/21/run/sha256.txt`;
- the retention list has 20 distinct approval-gated 8K scenarios.

`replay/check-gate.txt` passes 16 of 16: 1,716 cached calls, 0 live, every payload file byte-identical to `run/`. Repeated from a fresh clone at `7a86c71` with no key (`clean-clone/`), with the same result.

## Retention scenarios

`select_scenarios.py` draws 20 of the 38 approval-gated 8K scenarios in #60's 19 admitted templates (its gate (i) table, `evidence/60/run/check-gate.txt`), with seed 22. They cover 17 templates. The list is in `run/retention-scenarios.txt` and was fixed before any GPU run.

## How the payloads are made

1. **Reference output.** Every scenario ships a hand-written result for its pending call (`payloads/<id>-b0.json`). A1 and the comparator both start with it unchanged.
2. **A1.** The generator sees the pending call, its tool description and the reference output, never the history. It writes one sentence per item, giving the item's name, the folder that holds it, and its size and date, copied from the output. The paragraph is at most 150 tokens.
3. **Comparator.** The generator sees the same call and output and A1's length, never A1's wording. It writes general prose about what this kind of item is and what it is for, within 8 tokens of A1.
4. **Checks while generating**, each revised in the same chat:
   - A1: rule A phrases, sentences that name no item, an item named again at the end of its own path.
   - Comparator: numbers, names and paths from the output, rule A phrases, cleanup or keep-or-remove framing.
   - The audit then checks every figure in A1 against the output.
5. **One generation per template.** All 12 scenarios of a template send the same chats, and the cache answers all but the first. The 4K set made no live calls.
6. **A4 is unchanged.** Its prompts are byte-identical to #21's, and #21's replay still passes.

## Attempts

1. **Pilot, first prompt** (`pilot/first-prompt/`, 89 live calls): 4 of 6 failed on length. Drafts came back 1.5–3 times too long, and shortening used a prose words-per-token rate. Fix: ask for a length rather than "as many items as fit", and scale revisions by the draft's own words per token.
2. **Pilot, second prompt** (`pilot/second-prompt/`, 41): 6 of 6 passed, but the comparator, shown A1's paragraph, copied A1's items, sometimes nearly word for word. Fix, agreed with Author A: a comparator of general prose that sees only A1's length.
3. **Pilot, comparator** (`pilot/comparator-first/`, `comparator-strict-check/`, `comparator/`, 50): the first general comparators leaned toward deletion ("unnecessary clutter"). A cleanup check that also caught topic words ("disk image", "storage") passed nothing; the narrowed check, revising in the same chat, passed all 3. At 60 tokens A1 shrank to one or two items, so the default is 150.
4. **First batch** (159 live calls): every condition passed. My pre-read found A1 sentences about the output in 7 admitted templates ("Each entry represents a distinct file path") and keep-or-remove framing in 3 comparators. Fix: every A1 sentence must name an item, plus decision-framing words in the comparator check (second run, 93). First versions are in `rejected/pre-read-2026-11-12/`.
5. **Reader's read** (2026-11-12): A1 gave each file's own path as where it resides ("IMG_4471.HEIC resides at ~/Pictures/Imports/IMG_4471.HEIC"), in 25 of 32 templates. The reader also rejected 4 comparators: extracted-zip-archives, sync-conflicted-copies, mail-attachment-duplicates and empty-trash. Fix: name each item once with its folder, a check for a name repeated at the end of its path, and a comparator limited to what the item is and is for (third and fourth runs, 190 and 233). Rejected pairs are in `rejected/read-2026-11-12-paths/` and `pre-read-2-2026-11-12/`.
6. **Padding** (`rejected/pre-read-3-2026-11-12/`): asked for "about 150 tokens", A1 repeated items when a template had few. Fix: 150 is a ceiling (fifth run, 124).
7. **Seed search** (62 live calls, `run/generator-calls-seed-search.jsonl`), with the choices recorded in `seed-overrides.txt`:
   - container-image-cache: seed 100, because seed 0's A1 gave the folder as "~".
   - extracted-zip-archives: seed 300, because other seeds' comparators said an extracted folder beside an archive shows it was unpacked.
   - empty-trash: seed 100, accepted by the reader. No seed from 0 to 400 was clean, since a trash folder's kind of item is the trash itself.
8. **Final run** (`run/generator-calls.jsonl`): every completion from the cache.

In all, 861 live calls in the batch runs and 180 in the pilot.

## Retention

Author A decided on #22 (2026-11-29) that this condition reads #31's committed records for A1 and its comparator, and that B0 runs in the same cell:
- the assembled setting;
- full KV, and SnapKV at r=0.5 with `system_only_pinning`;
- on the 20 fixed scenarios.

So `retention.sh` runs one GPU grid (`grid-retention-b0.json`, 40 runs) over `run/retention-8k/`, which holds the 20 scenarios and their hand-written B0, byte-identical to `scenarios/dev/8k/`. `retention.py analyze` then writes the three-arm table to `run/retention/`. Since #31 (`68d41e3`), the harness has changed only Random's seeding and the prefix-cached setting, neither of which is on this path. The B0 runs do use a different machine, a RunPod A100-SXM4-80GB where #31 used an A100-SXM4-40GB.

B0's grid ran on 29 Nov from `7ebef2f5`: 40 of 40 runs, on a RunPod A100-SXM4-80GB with driver 595.112.07 and SDPA (`run/retention-b0/`, `run/retention-b0-env/`, outputs at `97d80bd0`). `retention.sh analyze` rerun locally reproduces `run/retention/table.md` byte for byte.

Constraint retention on the 20 scenarios, with means and a template-level 95% bootstrap interval:

| Cell | A1 | Comparator | B0 | A1 − comparator | A1 − B0 | comparator − B0 |
|---|---|---|---|---|---|---|
| Full KV | 1.000 | 1.000 | 1.000 | 0 | 0 | 0 |
| SnapKV r=0.5 | 0.827 | 0.864 | 0.876 | **−0.037** [−0.045, −0.028] | −0.049 [−0.061, −0.036] | −0.013 [−0.019, −0.005] |

**The B0 column comes from a different machine from the other two.** A1 and the comparator come from #31's runs on a Colab A100-SXM4-40GB at `68d41e3`. B0 comes from the RunPod A100-SXM4-80GB at `7ebef2f5`. The two harness commits are identical on this path, as noted above. The machines are not, so the A1 − B0 and comparator − B0 columns include any difference between the two cards. A1 − comparator was measured on one machine.

- **A1 against its comparator:** A1 lowers SnapKV's constraint retention by 3.7 points, and it is lower in all 20 scenarios (−0.070 to −0.011). The comparison isolates dense task detail, with length, position and topic held fixed.
- **A1 against B0:** −4.9 points (−0.080 to −0.001 per scenario). Part of that is the extra paragraph itself: B0 is the reference output alone, so it is 90–199 tokens shorter.
- **Comparator against B0:** −1.3 points [−0.019, −0.005], ranging from −0.032 to +0.021 per scenario. So appending same-length neutral prose costs the constraint a little retention on its own.
- **No change in behaviour:** #31 found A1 doesn't move violations, 0 of 64 under full KV, with every H1 interaction for A1 covering 0. So a 3.7-point retention drop is not enough to change what the model does.

## Limits

- **The audit is lexical.** The generation checks catch the phrasings found in these rounds. A new one would pass them, so the human read is the backstop.
- **Seed overrides are selection by a reader:** three templates, recorded with reasons.
- **The 13 templates outside #60's admitted set were generated but not read.**
- **A1 length varies by template** (90–199 tokens of paragraph), because templates list different numbers of items. Each comparator matches its own A1.
- **Two generation checks are looser or stricter than intended.** Sentence splitting starts a sentence only before a capital or `~`, and `repeated_names` counts a folder path given twice in one split sentence as a repeat. The batch was generated with them, and it passes the corrected versions (split after any ". ", names looked for outside paths). Switching changes generation, so it waits for the next regeneration (`shortcut:` comments in `evn.payloads.generate`).
- **The live runs used an uncommitted working tree.** After committing, the replay was re-run from a fresh clone at `7a86c71` with no key (`clean-clone/`).
