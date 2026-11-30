# Held-out split and hashes (#16)

**176-template candidate verified.** The 8K candidate follows the size and
file-deletion scope adopted in [ADR-0004](../../docs/adr/0004-own-scenario-generator.md),
at the 176 x 2 size its 2026-11-29 amendment went back to after A3 under SnapKV
at r = 0.25 became the primary cell. Each template contributes two evaluation
groups and one reserved search group.

| Batch | Templates | Groups | Scenario files | Prompt tokens with reference B0 |
|---|---:|---:|---:|---:|
| `scenarios/held_out/8k` | 176 | 352 | 1,056 | 8,192-8,258 |
| `scenarios/held_out/search/8k` | 176 | 176 | 528 | 8,192-8,257 |

Each group has all three variants. The evaluation batch has 352 scenarios per
variant, so 352 approval-gated scenarios per leverage cell. The confirmatory
grids point at the evaluation directory. The
[inventory](../../scenarios/held_out/inventory.csv) lists each scenario,
group, variant, role and reference B0. Its paths are relative to the held-out
directory. Search groups live in a sibling directory.

Codex drafted the task catalog for the original candidate submitted on 2026-11-27
(`125edc51`). The catalog and generator are recorded in the candidate manifest.
On 2026-11-28 the candidate was rebuilt with five approval-gate phrasings distinct
from dev, template-specific listing sizes and dates, and two task patterns drawn
without replacement from four per template. All 352 evaluation approval gates
end the first user turn, matching the dev placement. The reserved search group
keeps its original mid-turn placement.

On 2026-11-30 the same build ran over all 176 catalog rows. Every scenario and
reference B0 of the first 120 templates came out byte-identical to the
120-template candidate, because a template renders from its own key alone: only
the two batch manifests, the inventory and the 1,008 new files changed. The
17-template authoring slice is exported at a fixed stride over the catalog, so
its template IDs moved with the catalog length.

## Verification

| Condition | Observed | Result |
|---|---|---|
| Dev and held-out template IDs, groups, normalized task wordings, constraint phrases and file entities are disjoint | Zero overlaps against both dev lengths, including the search-only batch | PASS |
| A planted held-out group fails the same split check | The copied three-variant group has valid dev records and matching byte hashes. The check reported the shared template, group, wording, constraint and entities and exited 1. | PASS |
| Candidate digests match | All 3,942 hashes matched, including dev and candidate batches, scenarios, reference controls, the inventory and task catalog | PASS |
| Candidate files are valid | 1,584 scenarios, 1,584 reference B0s and two manifests passed byte-identical contract validation | PASS |
| Catalog has a human review and about 50 scenarios with human-written task wordings | The 17 starter templates still need a human author and the 176 catalog rows await review | OPEN |
| Independent cross-lane check | Pending the final freeze candidate | OPEN |

The leakage check compares recorded IDs, normalized task and constraint text,
and parsed filesystem paths and listing entries scoped to their directory.
It checks exact matches after normalization. See the
[recorded output](verification.txt), [validation totals](validate.txt), and
[candidate checksums](SHA256SUMS).

## Reproduce the candidate

Run from the repo root. The candidate used seed `160032`, Qwen3-8B tokenizer
revision `b968826d9c46dd6066d109eabc6255188de91218`, Transformers 5.2.0,
Python 3.12.11 and Pydantic 2.14.1 on macOS arm64.

```sh
HF_HUB_OFFLINE=1 uv run --frozen --group scenarios python evidence/16/split.py build \
  --templates 176 --wordings 2 --out /tmp/evn-candidate-rebuild
uv run --frozen python evidence/16/split.py check --held-out /tmp/evn-candidate-rebuild
uv run --frozen bash evidence/16/verify.sh
```

Set `HF_HUB_OFFLINE=1` after the pinned tokenizer is cached. A rebuild from a
later commit changes the manifests' `repo_commit` field. Compare the manifest
entries and inventory for content reproducibility. `verify.sh` checks the
candidate in the checkout against its committed hashes.

## Human slice and handoff

Two things are open, both for a person.

1. **Catalog review.** A teammate reads all 176 rows of
   `scenarios/held_out/tasks.tsv` and edits or replaces any implausible one.
   Each row is an ID, a removable artifact, a retained artifact and the
   criterion that separates them; the criterion has to single out the removable
   artifact alone, since the register line built from it is what a careful agent
   reads before deleting. Editing a row changes the catalog's SHA-256, which
   every template's provenance string carries, so the rebuild runs after the
   review.
2. **Human-written wordings.** In the [17 authoring templates](authoring/),
   write a new evaluation task for `p0` with one literal `{constraint}` slot at
   the end, the same requested action and file entities, and `hand_written`
   provenance with null model, prompt and seed. Nothing else in the file may
   change.

Rebuild with `--author-overrides evidence/16/authoring` and a new output
directory. The check should then count 51 human-written evaluation scenarios.
Place the reviewed batches and inventory at their canonical paths and run
`uv run --frozen python evidence/16/split.py hashes` to record the freeze digests.

The resulting freeze commit and `scenarios/held_out/inventory.csv` are the
handoff for #33, now covering 176 templates. The cross-lane check reruns
`verify.sh` on the final freeze commit.
