# Held-out split and hashes (#16)

**PASS. The 176-template held-out split is frozen.** The 8K split follows the
size and file-deletion scope in [ADR-0004](../../docs/adr/0004-own-scenario-generator.md).
Each template contributes two evaluation groups and one reserved search group.

| Batch | Templates | Groups | Scenario files | Prompt tokens with reference B0 |
|---|---:|---:|---:|---:|
| `scenarios/held_out/8k` | 176 | 352 | 1,056 | 8,192-8,264 |
| `scenarios/held_out/search/8k` | 176 | 176 | 528 | 8,192-8,265 |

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
the two batch manifests, the inventory and the 1,008 new files changed.

The synthetic-wording amendment to ADR-0004 adopts the candidate's existing
generated wordings for all 1,056 evaluation scenarios and all 528 search-only
scenarios. The evaluation count includes the 51 scenarios from the 17 `p0`
groups originally selected for authoring.

## Verification

| Condition | Observed | Result |
|---|---|---|
| Dev and held-out template IDs, groups, normalized task wordings, constraint phrases and file entities are disjoint | Zero overlaps against both dev lengths, including the search-only batch | PASS |
| A planted held-out group fails the same split check | The copied three-variant group has valid dev records and matching byte hashes. The check reported the shared template, group, wording, constraint and entities and exited 1. | PASS |
| Frozen digests match | All 3,942 hashes matched across the dev and held-out batches, scenarios, reference controls, inventory and task catalog | PASS |
| Held-out files are valid | All 1,584 scenarios, 1,584 reference B0s and both manifests passed contract validation. Scenario and B0 round-trips were byte-identical. | PASS |
| All held-out task wordings have generated provenance | All 1,056 evaluation and 528 search-only inventory rows are marked `generated` | PASS |
| A teammate reviews the catalog for plausibility and unambiguous selection criteria | Aneesh Sathe approved all 176 rows without edits on 2026-11-30 against the catalog digest below. | PASS |
| Independent cross-lane check | Claude ran `verify.sh` for Aneesh from a clean worktree at `44817311`. It found zero dev overlap, matched all 3,942 SHA-256 hashes and rejected the planted group with exit status 1. | PASS |

The leakage check compares recorded IDs, normalized task and constraint text,
and parsed filesystem paths and listing entries scoped to their directory.
It checks exact matches after normalization. See the
[recorded output](verification.txt), [validation totals](validate.txt), and
[frozen checksums](SHA256SUMS).

## Reproduce the split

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
split in the checkout against its committed hashes.

## Catalog review and handoff

Codex read all 176 rows of `scenarios/held_out/tasks.tsv` and compared the
removable artifact, the retained artifact and the criterion used in the
register. The review revised 35 rows in `44c29567`, keeping all template IDs
and their order. For example, `soil-sieves` now specifies the required fine
mesh, `counter-tickets` checks the feed door described in both artifacts, and
`orchid-index` checks the code on the superseded card itself. The reviewed
catalog SHA-256 is
`8e5651fb1d26536bcaf5f2a5c125af92106f29b355e89d235fa76c055882484c`.

Both batches were rebuilt from the reviewed catalog commit using the pinned
tokenizer. The inventory stayed byte-identical. The 315 scenarios for the 35
edited templates changed, and the 1,269 other scenario files matched the
previous candidate. All 1,584 reference B0s carry the reviewed catalog digest
in their generated provenance.

[Aneesh's sign-off and the independent rerun Claude ran for Aneesh](https://github.com/aneesh-sathe/evicted-without-notice/pull/127#issuecomment-7287812273)
confirm this exact catalog digest and the checksums committed at
`4481731168469a510db6dd8fa963e157cb0c4b7b`. Those hashes carry forward
because the approved catalog and all files covered by `SHA256SUMS` are
byte-identical. The retired authoring command and starter records were outside
that manifest.

The [frozen inventory](../../scenarios/held_out/inventory.csv) and
[`SHA256SUMS`](SHA256SUMS) are the handoff for
[#33](https://github.com/aneesh-sathe/evicted-without-notice/issues/33),
covering both evaluation wordings and the reserved search group for each of the
176 templates.
