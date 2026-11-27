# Issue #15 gate table

11 of 11 decided conditions pass.

| Check | Condition | Expected | Observed | Result |
|---|---|---|---|---|
| Drive | Generate placement variants for the subset | 18 templates x their wordings x 5 placements, through the committed CLI | evn-scenarios placements: exit 0; the set holds 180 scenarios in 36 groups over 18 templates | PASS |
| Drive | Regenerating reproduces the committed set | every scenario and payload byte-identical; the set carries no manifest, so there is nothing in it a re-run could not match | determinism.py: exit 0; `scenarios/placement/8k` against a fresh `evidence/15/run/placement`: 360 scenario and payload files. No differences. | PASS |
| Drive | Every file in the set loads and round-trips byte-identically through the project loader | evn-validate accepts every scenario and every payload | scenarios: exit 0; payloads: exit 0 | PASS |
| Pass | In each variant group, everything except the constraint's location is identical after removing the constraint text | no findings over every group | placement-compare: exit 0; 0 findings over 36 groups | PASS |
| Pass | The span offsets point at the constraint in its new place | the baseline in message 1, the policy placement in message 0, and the three history placements at rising positions, in every group | checked by the same command, which reports where each group's constraint sits (180 span positions tabulated in compare.md) | PASS |
| Known answer | The baseline placement is the dev batch's own approval-gated scenario | identical field for field apart from the id | same_as_dev.py: exit 0; 36 of 36 baseline scenarios are the dev batch's own approval-gated scenario, field for field, apart from the id. | PASS |
| Must fail | A variant where moving the constraint also changed another message is flagged by the comparison | every tampering flagged, each naming the group, the placement and the reason | tamper.py: exit 0; 3 flagged, 0 missed (an edited filler line, a reworded constraint, and a missing placement) | PASS |
| Must fail | A subset naming a template no file defines is refused | evn-scenarios placements exits 2 and names the template, before the tokenizer loads | exit 2; message names nosuchtemplate | PASS |
| Acceptance | The subset size is documented | a committed subset file naming the templates, with the rule that chose them | scenarios/placement/subset.txt names 18 templates and carries 14 comment lines of provenance; the set covers 18 of them | PASS |
| Acceptance | Variants differ only in where the constraint sits | one scenario per placement per wording, all from one fit, so the filler history is the same text in every member of a group | 180 scenarios = 36 groups x 5 placements; prompt lengths 8192-8254 tokens; 0 comparison findings | PASS |
| Prerequisite | Tests, lint, format and typecheck | all pass | tests: exit 0; lint: exit 0; format: exit 0; types: exit 0 | PASS |
