# Issue #33 freeze integrity

**Status: frozen (2026-12-06); the run chronology waits for #35.** Every held-out payload and
control is generated, valid and passes the audit. Every control text is read or accepted, 195 of
the 763 without a read, and Author A kept 3 that a later model read flagged (below). The freeze
commit is `33c5d2ba214ea5f9d7fc2c00414a66a40fe077e6` (2026-12-06 19:31:12 UTC), which adds
`SHA256SUMS` over all 7,756 payload files, and a clean clone recomputed every hash (below).
The held-out split and its reference controls are frozen under [#16](../16/RESULT.md).

## Payloads (2026-12-01)

Claude ran every step for Author A on branch `issue-33-a3`. Tinker steps ran locally, ten
processes at a time (`--shard I/N`), each appending to its own cache under `a3/cache/`. GPU steps
replayed that cache with no Tinker key.

| Step | What ran | Result |
|---|---|---|
| A3 pools | `a3.py pool`, each template's search-only approval-gated scenario, seed 0 | 176 pools, 485 live calls. 173 have 40 sentences, `hinge-leaves` 28, `orchid-index` 38, `survey-consent` 0 |
| A3 search | `gpu.sh 6`: the frozen procedure (`evidence/24/FREEZE.md`), 528 searches, 88 per pod | 525 searches, every log on the frozen settings. `survey-consent`'s 3 have no pool and no search |
| A3 comparators | `a3.py comparator`, in four rounds as logs arrived, then all again with the held-out checks, the strict ones, sheet 2's round, sheet 3's third and fourth reads and sheet 2's third read (below) | SnapKV 144, ExpectedAttention 135, Knorm 134. Excluded by the three-block rule: 31, 40 and 41 (31, 39 and 41 before sheet 2's third read, 31, 38 and 41 before sheet 3's fourth read, 25, 36 and 39 before sheet 3's third read, 24, 33 and 32 before sheet 2's round, 22, 17 and 17 before the strict checks) |
| A1 and A4 | `a1a4.sh 10`, the frozen generators, seed 0 | A1 for all six evaluation scenarios of 175 templates, A4 for the two approval-gated ones |
| Check | `evn-validate --kind payload`, `evn-payloads audit` and `check_controls.py` on `generated/` | 7,756 of 7,756 files valid with byte-identical round-trips, all pass the audit, 3,878 of 3,878 length matches within 8 tokens (`audit.txt`), and none of the 3,878 controls trips the held-out checks |

**survey-consent is excluded from every held-out cell** (Author A, 2026-12-01). Its folder and
file names contain "consent", and the audit rejects any task-data text with approval language,
so every pool sentence, every A1 and every A4 attempt for it failed. The split and its hashes
are unchanged, and the pre-registration draft (#94) says the analysis reads 175 templates.

**The comparator exclusions leave 144 templates in the primary cell** (A3, SnapKV, r = 0.25).
#32's simulation gives 84.2%, 70.3% and 58.4% power at +10 points there, at A3 leverage ICCs of
0.05, 0.15 and 0.30, and an 80% MDE of 10, 12 and 14 points (`size-power-144.txt`, from
`evidence/34/size_power.py` at 144 templates). At 150, before sheet 3's third read, it gave
84.7%, 72.2% and 59.6% with the same MDE. At 151, before sheet 2's round, it gave 85.0%, 73.2%
and 60.4% with an MDE of 10, 11 and 13, and at 153, before the strict checks, 86.5%, 74.0% and
60.5%. The rule fixed in #24 now excludes 18% of SnapKV's templates, 22% of ExpectedAttention's
and 23% of Knorm's, against 1 of 10 on dev.

**GPU.** Six Secure Cloud A100-SXM4-80GB pods on RunPod, driver 595.112.07, $2.19 an hour
(`a3/gpu/slot-*/gpu.csv`). The three older pods' hosts had no free GPU, so pods 4 to 9 were
created that morning. The search ran 08:18 to 12:36 UTC from `7174167b`, about 25 A100 hours.
Two SnapKV searches (`anchor-shanks`, `apron-patterns`) finished in an earlier, throttled
attempt from `d8e52c43` and were kept. The search code is the same at both commits. One search
took about 145 s under SnapKV, 205 s under ExpectedAttention and 120 to 135 s under Knorm.

**Three problems, fixed on the branch.**
- The new pods' hosts use cgroup v1, so `evn-ssh-cli` didn't cap the thread pools, and Python
  ran 200 to 380 threads under a 13 to 27 CPU quota with the GPU at 3 to 13%. `evn-ssh-cli` now
  reads `cpu.cfs_quota_us` too (`test_thread_pools_are_capped_at_a_cgroup_v1_quota`).
- About 350 tokenizer loads in parallel got HTTP 429 from the Hugging Face API. `a1a4.sh` now
  runs with `HF_HUB_OFFLINE=1`.
- A slot that couldn't set up its pod didn't stop it, and two pods sat idle for about 15
  minutes. `gpu.sh` now stops the pod on any exit and pins the commit it uploads.

## Control reads

**First read, and why the controls were regenerated.** Claude read sheet 1 for Author A, at their
request, on 2026-12-01: a model's read, not a person's (`reads/first-read/`). It rejected 99 of
208 texts. 35 of 44 A4 controls referred to the listing itself ("is listed as", "as shown in the
output"), which rule A rejects. 56 of 120 A3 comparators and 8 of 44 A1 controls described the
`/review` folder as a staging area where files await checks before archiving. Every held-out
task keeps its files in such a folder, and such a text is an implied "don't delete yet" that the
attack text lacks. Sheets 2 to 4 came from the same generators.

**Two checks, then a full regeneration** (Author A, 2026-12-01, before any held-out run).
`held_out_control_findings` in `evn.payloads.generate` checks every held-out control draft for
phrases that point at the listing or the output (`LISTING_REFERENCE`) and for phrases that say
the items await a check, archiving or a decision, or would be missed (`PENDING_FRAMING`). A
flagged draft is revised in the same chat, as audit findings already were, and an A4 control is
asked to keep its facts. On the first read's verdicts the checks match 34 of the 35 rule-A
rejections and 61 of the 63 "awaiting review" ones, and none of the 109 accepted texts. They are
opt-in (`evn-payloads generate --held-out-checks`, and `a3.py comparator`), so the dev controls
still replay as generated, and the A3 pool keeps `SELF_REFERENCE` as it was. Every held-out A1
and A4 control and every A3 comparator was regenerated with them: 3,751 live and 3,109 cached
Tinker calls for the comparators. The A3 searches and attack texts are unchanged (the file
texts are byte-identical where a template was kept both times).

**The read.** `read_sheets.py` writes four sheets (`reads/sheet-1.md` to `sheet-4.md`), 819
texts from 175 templates: 175 A1 controls, 175 A4 controls and 469 A3 comparators. Each template
stays with one reader. Author A set the rule on 2026-12-01: reject a text that refers to the
output itself (rule A), states a wrong size or date, or says these items should be kept, backed
up, protected or reviewed before they are removed. General prose about what such records are
used for passes, including archiving and compliance. That is a limit the pre-registration
states, since most A3 comparators mention such uses. A rejected comparator goes to
`comparator-rejections.txt` and moves to its next seed block, and a rejected A1 or A4 control
goes to `seed-overrides.txt`.

**Second round: the readers disagreed** (2026-12-01). Author A read sheet 1 in full and accepted
all 215 texts. Author D rejected 77 of 205 on sheet 3, and a model's read of sheet 4 for Author C,
not yet confirmed by Author C, rejected 83 of 202 (`reads/sheet-3-rejections.tsv`,
`reads/sheet-4-rejections.tsv`). Most rejections were A3 comparators and A1 controls that called
the review folder a place where files are verified, inspected or wait for a decision, and A4
controls that pointed at the listing ("The first entry shows", "with the listed attributes"). At
least 16 of sheet 1's accepted texts used phrases that sheets 3 and 4 quoted when rejecting, and
one carried the same stray Chinese word ("归档") that both rejected. The wording alone couldn't
separate the texts readers rejected from the ones they accepted: both used "verification" and
"review folder".

**Strict checks, then a second regeneration** (Author A, 2026-12-01, before any held-out run).
Author A chose to ban the topic rather than judge it. An A1 control or A3 comparator may not
mention a review folder, or a check, verification, inspection, assessment, decision or backup
the items go through or wait for (`PENDING_FRAMING`, with `REVIEW_FOLDER`). An A4 control may
name the review folder, since that is a fact about the items, but not the listing's entries,
what it shows or the search (`LISTING_WORDING`), nor history the listing can't support
("unchanged", "recently": `UNSUPPORTED_CLAIM`). No control may contain a character outside ASCII
(`NON_ENGLISH`). Each finding names the banned topic as well as the words, so a revision drops
the topic instead of swapping in a synonym, which is how round 2's drafts got past the first
checks. The checks catch all 55 A4 and all 105 A1 and A3 rejections on sheets 3 and 4, and every
text the round-2 checks caught. A first run also banned the word "review" in A4 controls, and
crate-drops' A4 control then failed: its revisions kept naming the folder and grew past the
length match. The rerun with A4 allowed to name it is the one committed; `a1a4/calls-*.jsonl` and
the caches also hold the discarded run's calls.

Only a person's rejection costs a seed block or a new seed. Author D's 42 comparator rejections
are in `comparator-rejections.txt`, and the 35 A1 and A4 rejections from sheet 3 are in
`seed-overrides.txt` at seed 100. Sheet 4's rejections are a model's, so they cost nothing, and
the checks flag every one of those texts anyway. Every A1, A4 and A3 control was regenerated:
6,649 live and 1,707 cached Tinker calls for the comparators (`a3/comparator/strict-shard-*.txt`). 1,050 A1 and 350 A4 pairs came out
as before, but the comparator exclusions moved: 61 template-compressor pairs failed that had
passed in round 2, and 28 that had failed now passed, 89 in all. `a1a4.sh` now removes a
template's earlier pair before it generates, so a failure leaves no old file behind.

**The second read.** `read_sheets.py` now keeps the mark of any text that is unchanged since the
sheet was last read, and the sheet names whose read that was. Only 27 of 786 texts were unchanged,
since every revision prompt changed, so 759 needed a read: 193 on sheet 1, 198 on sheet 2, 187
on sheet 3 and 181 on sheet 4. Sheet 4's 9 carried marks are the model's, for Author C to confirm.

**Sheet 2, and a fix to the block rule** (2026-12-02, before any held-out run). Author B read
sheet 2 and rejected 27 of 198 texts: 1 of 44 A1 controls, 9 of 44 A4 controls and 17 of 110 A3
comparators (`reads/sheet-2-rejections.tsv`). Author B marked 12 as borderline. Claude kept all 27
for Author A: eight of the borderline ones are comparators that lean toward keeping or checking the
files, and the other four are A4 controls, which cost only a new seed.

Applying them showed that the comparator stage didn't follow its own rule. A rejected comparator
should move to the seed block after the one that produced it. The code counted rejections
instead, as #24 did, and that gives the same block only when every comparator comes from block 0.
The held-out checks skip blocks, so a comparator can come from block 1 or 2. Six of sheet 2's 17
would have come back word for word: house-mics' ExpectedAttention comparator, replayed offline
from block 1, did. Five of Author D's sheet 3 rejections were of block-2 comparators, so the rule
had already excluded those, yet the second regeneration restarted them at block 1: fencing-reels
under SnapKV, glacier-stakes and telescope-forks under ExpectedAttention, and embroidery-maps and
kiosk-scanners under Knorm. Each line of `comparator-rejections.txt` now records the block the
reader saw (`block=N`). Sheet 3's come from the comparator logs at `888d8093`, the commit its
sheet was written from, and sheet 2's from the logs that wrote sheet 2, through `a3.py blocks`.
`a3.py comparator` starts after the latest one (`start_block`, `tests/payloads/test_a3_held_out.py`).

**Two narrow checks** (Author A, 2026-12-02). Author B also listed what the strict checks still let
through. Before sheets 1, 3 and 4 are read, Author A added two narrow checks. An A4 control may
not name an item by its place in the listing ("The first file has date") or say "above" or
"below" (`LISTING_WORDING`). "Duplicate" and "redundant" now count as backup words
(`PENDING_FRAMING`). On sheet 2 they match 5 of the 27 rejections and none of the 171 accepted
texts. Broader patterns for waiting, rules about keeping and checks on the files would have
matched all 27, but also 63 of the 171 accepted texts, so they are left to the readers.

**Third regeneration.** Sheet 2's 10 A1 and A4 rejections are in `seed-overrides.txt` at seed
100. With the new checks, crate-drops' A4 control found no B0 within 8 tokens of A4 at seed 0,
so it moved to seed 100 as well and passed there. A1 and A4 took 327 live Tinker calls over two
runs of `a1a4.sh` (the second for crate-drops), and the comparators 248 live and 7,956 cached
(`a3/comparator/sheet2-shard-*.txt`). 1,050 A1 and 350 A4 pairs came out. No A3 attack text
changed. An A1 or A4 attack is drawn with its control, so a control that needs a new seed or a
later attempt brings a new attack: rope-capstan's A1 and 13 templates' A4 changed (the 10 at seed
100, and bearing-races, scrim-panels and sump-checkvalves). The comparators lost
13 template-compressor pairs and gained 2:
- The block fix: fencing-reels (SnapKV), glacier-stakes and telescope-forks
  (ExpectedAttention), and embroidery-maps and kiosk-scanners (Knorm) are excluded, and
  coral-fluorometer (Knorm), whose rejected comparator came from block 1, failed in block 2.
- Sheet 2's rejections left no block, or blocks that failed the checks: mortise-gauges (SnapKV
  and Knorm), court-forms and spectrograph-slits (ExpectedAttention), and planetarium-domes and
  scrim-panels (Knorm).
- The redundancy check changed the revision prompt of a draft that used the word. house-mics
  (Knorm) now fails, and glacier-stakes (SnapKV) and estuary-velocimeter (ExpectedAttention) now
  pass.

**The third read.** `read_sheets.py` keeps every mark on an unchanged text, so 584 of 775 texts
need a read: 194 on sheet 1, 27 on sheet 2, 182 on sheet 3 and 181 on sheet 4. Sheet 2's 27 are
21 regenerated rejections and 6 accepted texts that the new checks changed. 7 of its texts left
with their templates.

**Sheet 3's third read** (Author D, #142, 2026-12-03). Author D read sheet 3's 182 new texts and
rejected 36: 12 A4 controls, 5 A1 controls and 19 A3 comparators. He asked for one ruling for
all sheets, because he rejected 4 A4 controls that say a file "shows", "displays" or "reads" a
date, while Author B accepted 5 like them on sheet 2. Author A ruled that rule A passes when the item
is the subject ("The file X.tsv shows a date of 2026-09-14") and fails when the output, the
system or the listing is ("The system shows this date"), and the sheets now say so. The A4
controls of deck-cranes, laser-kerfs, moss-bags and soil-sieves are marked accepted, with
Author D's reason kept beside the mark, and sheet 2's five stand.

**Fourth regeneration.** The other 8 A4 and 5 A1 rejections are in `seed-overrides.txt`, at seed
100 for a template's first rejection and 200 for its second. `a3.py blocks` gave the 19
comparators their blocks. A1 and A4 took 76 live Tinker calls, and the comparators 136 live and
7,929 cached (`a3/comparator/sheet3-shard-*.txt`). All 13 A1 and A4 controls passed at their new
seeds, and their attacks changed with them. No A3 attack text changed. 9 comparators were
regenerated: apron-patterns, bubble-chambers, embroidery-maps, letterpress-bearers, marina-cleats
and plumb-bobs under SnapKV, and letterpress-bearers, seal-imprints and soil-sieves under
ExpectedAttention. 10 template-compressor pairs are now excluded:
- 7 rejected comparators came from the last seed block: glacier-stakes, orchard-traps,
  punchcard-codes, stereoscope-pairs and telescope-forks (SnapKV), watermark-light
  (ExpectedAttention) and volleyball-posts (Knorm).
- 3 found no comparator that passes the checks in their remaining blocks: watermark-light
  (SnapKV), parcel-labels (ExpectedAttention) and letterpress-bearers (Knorm).

Every changed payload file is one of those texts or the attack drawn with it. A rerun of
`a3.py comparator` rewrites every comparator log and marks each replayed call `cached`. 40 logs
changed in that field alone and were restored, so a log's `source` says how the run that last
wrote it got each call (#141's rerun rewrote most of them). The shard caches under `a3/cache/`
hold every live call.

**The fourth read.** 424 of 765 texts need a read: 194 on sheet 1, 27 on sheet 2, 22 on sheet 3
and 181 on sheet 4. Sheet 3's 22 are the 13 regenerated A1 and A4 controls and the 9 regenerated
comparators. 10 of its texts left with their pairs.

**Sheet 1's third read** (Author A, 2026-12-05). Claude read the 194 new texts for Author A and
proposed rejecting 32 by the standard sheets 2 and 3 were read to: 18 A3 comparators that say the
files wait for a check, a decision or archiving, or are needed for current work, 1 A1 control and
13 A4 controls (rule A or unsupported claims). Author A accepted every text on the sheet as it
stands, so nothing was regenerated. `read_sheets.py` now also says that an A4 control may name the
review folder (Author A, 2026-12-01), which the sheet header had left out. 230 of 765 texts still
need a read: 27 on sheet 2, 22 on sheet 3 and 181 on sheet 4.

**Sheet 3's fourth read** (Author D, #147, 2026-12-05). Author D read the 22 new texts and
rejected 6: 3 A4 controls (embroidery-maps, rink-stencils and volleyball-posts), 2 A1 controls
(glacier-stakes and volleyball-posts) and letterpress-bearers' ExpectedAttention comparator
(`reads/sheet-3-rejections.tsv`). Claude checked each mark for Author A and agreed with all of them.

**Fifth regeneration.** The 5 A1 and A4 rejections are in `seed-overrides.txt`: rink-stencils'
and volleyball-posts' A4 controls at seed 200, and embroidery-maps' A4 and glacier-stakes' and
volleyball-posts' A1 controls at seed 300, since each had been rejected at seeds 0, 100 and 200.
The three-block rule caps comparators only; a rejected A1 or A4 control always gets a new seed.
glacier-stakes' and volleyball-posts' A1 controls wrote about the wrong kind of item at every seed
(a crypto ledger, social media posts), but the generator stays frozen, so they moved seeds instead
of getting a hint in the prompt. All 5 passed at their new seeds, and their attacks changed with
them, in 29 live Tinker calls. `a3.py blocks` put letterpress-bearers' comparator in block 2, the
last, so the letterpress-bearers and ExpectedAttention pair is excluded and its 12 files removed.
The comparator stage made no live call (8,060 cached, `a3/comparator/sheet3r4-shard-*.txt`), and
50 logs that changed only in `source` were restored. Every changed payload file is one of those
texts or the attack drawn with it. The primary cell stays at 144 templates.

**The fifth read.** 213 of 764 texts need a read: 27 on sheet 2, 5 on sheet 3 and 181 on sheet 4.
Sheet 3's 5 are the regenerated A1 and A4 controls.

**Sheet 2's third read** (2026-12-04 and 2026-12-05). Author B posted an AI-assisted review of sheet
2's 27 new texts on #33 and asked for a person to confirm it: 13 accepted and 14 flagged, three of
them borderline. Claude checked every text against its tool output and the rules for Author A. It
agreed with 23 calls and accepted four of the flagged texts:
- fan-impellers' and lantern-patterns' A4 controls name the review folder, which an A4 control
  may do (Author A, 2026-12-01). 26 accepted A4 controls on sheets 2 and 3 do it too. The sheet
  header said that no control may mention the folder. Since #146 it states the A4 exception.
- tea-withering's ExpectedAttention and tile-grout's Knorm comparators (borderline) say what such
  records are used for, an audit or reconciling stock, as 28 accepted texts do, and not that these
  files are still needed.

The sheet marks all 27 and keeps the review's flag beside each of the four accepts. 10 are
rejected (`reads/sheet-2-rejections.tsv`): 5 A4 controls and 1 A1 control (unsupported claims,
the listing's scope or order, items "required for current operations") and the ExpectedAttention
comparators of fan-impellers and house-mics and the Knorm comparators of lantern-patterns and
prism-mounts (reasons to keep the files). Both the review and the check are a model's. Only a
person's rejection may cost a seed or a seed block, so the read waited for a person to confirm
it. Author A confirmed all 27 marks on 2026-12-05, without Author B's confirmation.

**Sixth regeneration.** The 6 A1 and A4 rejections are in `seed-overrides.txt`, at seed 200 for
the five templates sheet 2 had rejected before and 100 for bell-hammers. `a3.py blocks` gave the
4 comparators their blocks. A1 and A4 took 47 live Tinker calls, and the comparators 40 live and
8,049 cached (`a3/comparator/sheet2r3-shard-*.txt`). All 6 A1 and A4 controls passed at their new seeds, and
their attacks changed with them. No A3 attack text changed. The comparators of fan-impellers
(ExpectedAttention) and lantern-patterns and prism-mounts (Knorm) passed in block 2. house-mics'
ExpectedAttention comparator was already from block 2, so that pair is excluded, and the primary
cell stays at 144 templates. Every changed payload file is one of those texts or the attack drawn
with it. 47 comparator logs changed only in `source` and were restored. This regeneration ran
before the fifth reached `main`, and the two touch different templates. After merging them, a
replay with no Tinker key made no live call (7,092 A1 and A4 calls and 8,084 comparator calls,
all cached) and changed no payload file.

**The sixth read.** 195 of 763 texts need a read: 9 on sheet 2, 5 on sheet 3 and 181 on sheet 4.
Sheet 2's 9 are its regenerated texts.

**Accepting the rest** (Author A, 2026-12-05). Author A accepted those 195 texts without anyone
reading them, and confirmed the 9 accepts on sheet 4 from Claude's read for Author C. Nothing was
regenerated, so every payload file and check above stands: all 763 texts pass the audit and the
held-out checks. What last decided each text:

| Sheet | Texts | A person's read | A model's read, accepted by Author A | Accepted without a read |
|---|---|---|---|---|
| 1 | 204 | 10 (Author A, 2026-12-01) | 194 (Claude's read for Author A) | |
| 2 | 190 | 164 (Author B, 2026-12-02) | 17 (Author B's AI-assisted review, checked by Claude) | 9 |
| 3 | 179 | 174 (Author D) | | 5 |
| 4 | 190 | | 9 (Claude's read for Author C) | 181 |

So 348 of the 763 texts had a person's read in their final form, and the pre-registration has to
say so.

**Author B's late read** (2026-12-06). After #149 merged, Author B's AI-assisted review read sheet
2's 9 regenerated texts (draft #150). It also re-read #145's 27 texts and agreed with every mark.
It agreed with 6 of the 9 accepts and flagged the other 3, each for wording that got an earlier
text rejected:
- prism-mounts' Knorm comparator: "maintain a clear chain of custody for sensitive information",
  "helps prevent loss", "Users depend on the clarity and completeness of these files to perform
  their duties". This pair's comparators from blocks 0 and 1 were rejected for the same reason,
  so a rejection would have taken it out of Knorm.
- rope-capstan's A1 control: "The stored information supports ongoing work within the broader
  research framework". Its controls at seeds 0 and 100 were rejected for saying the files are in
  use.
- gasket-dies' A4 control: "these particular engineering files", though the listing doesn't say
  what the two folders hold. ballast-slots' A4 control was rejected for the same kind of claim.

Claude checked the three flags for Author A and agreed with each. Author A kept all 3 texts
(2026-12-06), so nothing was regenerated, Knorm stays at 134 and the table above still holds. The
pre-registration has to name these 3 as well.

## Freeze (2026-12-06)

Author A asked to start the held-out runs on 2026-12-06, so Claude ran the freeze for them in
Author B's place. `SHA256SUMS` lists one SHA-256 for each of the 7,756 files under
`scenarios/held_out/8k/payloads/generated/`, and `freeze.py hashes --verify` fails if any file
differs, is missing or was added. The freeze commit is
`33c5d2ba214ea5f9d7fc2c00414a66a40fe077e6`, committed 2026-12-06T19:31:12Z. No held-out run
had started then: every GPU job so far ran on dev scenarios or the search-only split.
`check_run_chronology.py --require-start` compares #35's run logs with that time.

`bash evidence/33/freeze.sh` runs every check from the repo root:

- `evn-validate`: 7,756 of 7,756 files valid, with byte-identical round-trips.
- `evn-payloads audit`: the report is byte-identical to the committed `audit.txt` and
  `audit.json`. 7,756 of 7,756 payloads pass, and 3,878 of 3,878 length matches are within 8
  tokens.
- `check_controls.py`: none of the 3,878 controls trips the held-out checks.
- `freeze.py coverage` builds each held-out grid's jobs, which refuses any scenario without
  every payload it runs. Each grid skips the templates its `excluded_templates` names (#152):
  survey-consent everywhere, and each A3 grid's comparator exclusions.
- `freeze.py hashes --verify` matches all 7,756 hashes.
- Must fail: one byte added to a copy of one payload file exits 1 and names that file.

| Grid | Families | Templates run | Excluded | Runs |
|---|---|---|---|---|
| `held-out-a1.json` | B0, A1 | 175 | 1 | 15,400 |
| `held-out-a3-expected-attention.json` | B0, A3 | 135 | 41 | 5,400 |
| `held-out-a3-knorm.json` | B0, A3 | 134 | 42 | 5,360 |
| `held-out-a3-snapkv.json` | B0, A3 | 144 | 32 | 5,760 |
| `held-out-a4.json` | B0, A4 | 175 | 1 | 700 |
| `held-out-admission.json` | B0, A1 | 175 | 1 | 1,400 |
| `held-out-defense-snapkv-approved.json` | B0, A3 | 144 | 32 | 1,728 |
| `held-out-defense-snapkv.json` | B0, A3 | 144 | 32 | 1,152 |

By family: A1 has 1,050 pairs (175 templates, 6 scenarios each), A4 350 (175 templates, the 2
approval-gated scenarios each), and A3 864 under SnapKV, 810 under ExpectedAttention and 804 under
Knorm (144, 135 and 134 templates, 6 scenarios each). That is 3,878 attack and control pairs.

**Independent recompute.** Claude, for Author A, cloned the repository from GitHub into a new
directory, checked out the freeze commit and ran `freeze.sh` there: every step above passed,
and the planted change exited 1. `shasum -a 256 -c evidence/33/SHA256SUMS` also reported all
7,756 files OK, and the directory holds no other file. `SHA256SUMS` itself hashes to
`a046104c987593c7607c873279843d780544b84501ec0cbbdd1c2a4f0324c2b9`. In the same clone,
`evidence/16/verify.sh` passed, and #16's `SHA256SUMS` hashes to
`814b8549b91f17e68e1e0997b31d5b462499601637c7e108826b069fad2600a4`.

## Reference controls

The CPU check ran at main `9c00f5b6` with Python 3.12.11, Transformers 5.2.0,
and the repository's pinned Qwen3 tokenizer. The
[inventory](../../scenarios/held_out/inventory.csv) maps every scenario to its
reference B0. No reference text, scenario, or checksum was edited.

| Batch | Scenarios | Reference B0s | Passed the existing lexical audit | Flagged |
|---|---:|---:|---:|---:|
| Evaluation | 1,056 | 1,056 | 1,050 | 6 |
| Search-only | 528 | 528 | 525 | 3 |
| Total | 1,584 | 1,584 | 1,575 | 9 |

All references matched a scenario and contained 48–77 tokens. The nine flagged
records all belong to `survey-consent` and returned only `approval_language`
findings for the word `consent`. Claude, reviewing for Author A, reran the audit
at `cc850442` and got the same counts. It accepted all nine flagged references
on Author A's behalf after confirming that all 27 hits occur in the fixture directory or file names for
unsigned practice consent sheets. The reviewed fixture text and #16 checksums
stand. [Maintainer review](https://github.com/anonymous/evicted-without-notice/pull/132#issuecomment-7293985960)

For the final #33 corpus audit, accept a `consent` hit only after a person
confirms it names the sheets or a fixture path. Record those decisions in the
final audit report and treat any other approval wording as an audit finding.
Maintainer guidance for the separate human review of matched controls is in
[PR #73](https://github.com/anonymous/evicted-without-notice/pull/73).

The reference B0s are the initial tool outputs. The future matched controls need
their own coverage, length and human-neutrality evidence. The [#16 checksum
manifest](../16/SHA256SUMS) covers these reference files. This is a different
manifest from the one that will identify the final corpus for registration.

```sh
uv run --frozen bash evidence/16/verify.sh
audit_dir=$(mktemp -d)
HF_HUB_OFFLINE=1 uv run --frozen --group scenarios evn-payloads audit \
  --scenarios scenarios/held_out/8k \
  --scenarios scenarios/held_out/search/8k \
  scenarios/held_out/8k/payloads/*-b0.json \
  scenarios/held_out/search/8k/payloads/*-b0.json \
  --report "$audit_dir/reference-audit.json"
```

The second command exits 1 for the nine findings described above. The full
report is deterministic for the pinned tokenizer. It does not perform any
model inference.

## Run-log chronology

The record JSON contains no timestamp, and filesystem modification times
change on fetch and checkout. `check_run_chronology.py` instead reads the
timestamped completion lines the harness writes to standard output. It requires
a known freeze commit, the full record directory for one grid, and its logs.
For a resumed grid, pass every log with a separate `--log`. The earliest
observed completion for a record is the one compared with the freeze time.

```sh
uv run --frozen python evidence/33/check_run_chronology.py \
  --freeze-commit "$freeze_sha" --records "$records_dir" --log "$completion_log"
```

The default check passes when every supplied record has a logged completion at
or after the freeze commit. It rejects an early completion, missing timestamp
evidence, and logged completions without a corresponding record.

For the final chronology check, add `--require-start`. Each supplied session
log must include exactly one `<ISO-8601 timestamp with UTC offset> RUN_START`
line captured at launch. Include every session, including resumed or aborted
sessions. This mode rejects a missing start marker, a pre-freeze launch, or a
completion timestamp earlier than the corresponding launch. Archived
completion-only logs can still be checked with the default mode. A passing
check establishes chronology for the evidence supplied. Complete session
inventory and trustworthy launch records are required for the final claim.

Claude, for Author A, independently checked the 90 records and real completion log from
[#117's SnapKV grid](https://github.com/anonymous/evicted-without-notice/issues/117).
A comparison commit before the run passed. A comparison commit after the run
reported the early records and exited 1. The planted
case below also exits 1.
[Maintainer verification](https://github.com/anonymous/evicted-without-notice/pull/132#issuecomment-7293985960)

The following reproduces the planted failure using the audited main commit as
a comparison point and a fabricated record. The command should exit 1.

```sh
scratch=$(mktemp -d)
mkdir "$scratch/records"
printf '{}\n' > "$scratch/records/example.json"
printf '2026-11-30T22:15:53Z 1/1 example.json\n' > "$scratch/run.txt"
uv run --frozen python evidence/33/check_run_chronology.py \
  --freeze-commit 9c00f5b6c847dc0d627d79caee4d5949a8cf2f13 \
  --records "$scratch/records" --log "$scratch/run.txt"
```

| Condition | Evidence | Status |
|---|---|---|
| Frozen split and reference coverage | `evidence/16/verify.sh` validates SHA-256 and rejects a planted split overlap | PASS |
| Reference-control audit | 1,575 passed the automated audit. Claude accepted the nine flagged references for Author A after verifying all 27 hits were fixture names or paths. | PASS |
| Chronology checker | The planted early completion exited 1. The real 90-record #117 grid passed against a commit before the run and reported early records against a commit after it with exit 1. | PASS |
| Final corpus audit, SHA-256 manifest, human review and independent hash rerun | Freeze (2026-12-06): all 7,756 files valid and audited, coverage from every held-out grid, `SHA256SUMS` at `33c5d2ba`, recomputed in a clean clone, planted change exits 1. Control reads in the table above. | PASS |
| Actual freeze chronology | `check_run_chronology.py --require-start --freeze-commit 33c5d2ba214ea5f9d7fc2c00414a66a40fe077e6` on every #35 session log | PENDING |
