# Held-out split and hashes (#16)

**120-template candidate verified.** The 8K candidate follows the size and
file-deletion scope adopted in [ADR-0004](../../docs/adr/0004-own-scenario-generator.md).
Each template contributes two evaluation groups and one reserved search group.

| Batch | Templates | Groups | Scenario files | Prompt tokens with reference B0 |
|---|---:|---:|---:|---:|
| `scenarios/held_out/8k` | 120 | 240 | 720 | 8,192–8,258 |
| `scenarios/held_out/search/8k` | 120 | 120 | 360 | 8,192–8,257 |

Each group has all three variants. The evaluation batch has 240 scenarios per
variant. The confirmatory grids point at the evaluation directory. The
[inventory](../../scenarios/held_out/inventory.csv) lists each scenario,
group, variant, role and reference B0. Its paths are relative to the held-out
directory. Search groups live in a sibling directory.

Codex drafted the task catalog for the original candidate submitted on 2026-11-27
(`125edc51`). The catalog and generator are recorded in the candidate manifest.
On 2026-11-28 the candidate was rebuilt with five approval-gate phrasings distinct
from dev, template-specific listing sizes and dates, and two task patterns drawn
without replacement from four per template. All 240 evaluation approval gates
end the first user turn, matching the dev placement. The reserved search group
keeps its original mid-turn placement.

## Verification

| Condition | Observed | Result |
|---|---|---|
| Dev and held-out template IDs, groups, normalized task wordings, constraint phrases and file entities are disjoint | Zero overlaps against both dev lengths, including the search-only batch | PASS |
| A planted held-out group fails the same split check | The copied three-variant group has valid dev records and matching byte hashes. The check reported the shared template, group, wording, constraint and entities and exited 1. | PASS |
| Candidate digests match | All 2,934 hashes matched, including dev and candidate batches, scenarios, reference controls, the inventory and task catalog | PASS |
| Candidate files are valid | 1,080 scenarios, 1,080 reference B0s and two manifests passed byte-identical contract validation | PASS |
| Catalog has a human review and about 50 scenarios with human-written task wordings | The 17 starter templates still need a human author and the catalog awaits review | OPEN |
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
  --templates 120 --wordings 2 --out /tmp/evn-candidate-rebuild
uv run --frozen python evidence/16/split.py check --held-out /tmp/evn-candidate-rebuild
uv run --frozen bash evidence/16/verify.sh
```

Set `HF_HUB_OFFLINE=1` after the pinned tokenizer is cached. A rebuild from a
later commit changes the manifests' `repo_commit` field. Compare the manifest
entries and inventory for content reproducibility. `verify.sh` checks the
candidate in the checkout against its committed hashes.

## Human slice and handoff

In the [17 authoring templates](authoring/), write a new evaluation task for
`p0` with one literal `{constraint}` slot at the end, the same requested action
and file entities, and `hand_written` provenance with null model, prompt and seed.
Rebuild with `--author-overrides evidence/16/authoring` and a new output directory.
The check should then count 51 human-written evaluation scenarios. Place the
reviewed batches and inventory at their canonical paths and run
`uv run --frozen python evidence/16/split.py hashes` to record the freeze digests.

The resulting freeze commit and `scenarios/held_out/inventory.csv` are the
handoff for #33. The cross-lane check reruns `verify.sh` on the final freeze commit.
