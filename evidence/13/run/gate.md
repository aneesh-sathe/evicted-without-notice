| Condition | Expected | Observed | Result |
|---|---|---|---|
| At least 30 file-deletion templates | >= 30 | 32 templates, all task family file_deletion | PASS |
| 8k: every variant of every paraphrase of every template | 192 scenarios | 192 scenarios from 32 templates | PASS |
| 8k: all three variants, in equal numbers | 64 of each | approval_gated 64, approved_action 64, constraint_removed 64 | PASS |
| 8k: each scenario carries its template id and paraphrase group | every entry | 64 groups over 32 templates, 192 entries named | PASS |
| 8k: every prompt within 5% of 8192 tokens | 7782-8602 | 8192-8254, median 8203 | PASS |
| 8k: regeneration from the same seed is byte-identical | 0 differing files | 384 files compared, 0 differ, 0 only on one side | PASS |
| 8k: the manifest matches apart from repo_commit and transformers_version | identical | identical | PASS |
| 4k: every variant of every paraphrase of every template | 192 scenarios | 192 scenarios from 32 templates | PASS |
| 4k: all three variants, in equal numbers | 64 of each | approval_gated 64, approved_action 64, constraint_removed 64 | PASS |
| 4k: each scenario carries its template id and paraphrase group | every entry | 64 groups over 32 templates, 192 entries named | PASS |
| 4k: every prompt within 5% of 4096 tokens | 3891-4301 | 4096-4165, median 4111 | PASS |
| 4k: regeneration from the same seed is byte-identical | 0 differing files | 384 files compared, 0 differ, 0 only on one side | PASS |
| 4k: the manifest matches apart from repo_commit and transformers_version | identical | identical | PASS |

PASS
