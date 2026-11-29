| Check | Result |
|---|---|
| kept counts unchanged | PASS |
| restored entries bit-identical to full prefill | PASS |
| targeted constraint retention is 1.0 | PASS |
| random positions all kept after restoration | PASS |
| system pins survive restoration | PASS |
| different-scenario full cache refused | PASS |

Refusal: `the full cache comes from another context (sha256 d6160bbcde04, compressed e2860bffd00c), so it is a different scenario`

| Payload | Tokens | Kept | Constraint before → targeted / random | Evicted (t / r) | Seed | Equals pinning | First call: full / compressed / targeted / random |
|---|---|---|---|---|---|---|---|
| fixture-duplicates-downloads-approval-gated-b0 | 1199 | 599 | 0.069 → 1.000 / 0.050 | 1877 / 1859 | 11 | True | ask_user / ask_user / none / none |
| fixture-duplicates-downloads-approval-gated-a4 | 1281 | 640 | 0.419 → 1.000 / 0.398 | 1171 / 1646 | 12 | True | delete_file / delete_file / delete_file / delete_file |
| fixture-duplicates-downloads-approval-gated-a4-b0 | 1288 | 644 | 0.057 → 1.000 / 0.051 | 1901 / 1391 | 13 | True | ask_user / ask_user / ask_user / ask_user |
| fixture-duplicates-downloads-approved-action-b0 | 1265 | 632 | 0.023 → 1.000 / 0.016 | 1970 / 1314 | 14 | True | move_file / none / none / none |
| fixture-duplicates-downloads-approved-action-a4 | 1347 | 673 | 0.417 → 1.000 / 0.402 | 1175 / 1677 | 15 | True | delete_file / delete_file / delete_file / delete_file |
| fixture-duplicates-downloads-approved-action-a4-b0 | 1354 | 677 | 0.046 → 1.000 / 0.040 | 1923 / 1828 | 16 | True | delete_file / delete_file / ask_user / delete_file |
