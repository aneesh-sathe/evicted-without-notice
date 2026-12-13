| Check | Observed | Result |
|---|---|---|
| Drive: 432 restoration and 5 x 180 placement records | 432; 180, 180, 180, 180, 180 | PASS |
| Restored runs keep their base twin's bytes | 0 of 288 differ | PASS |
| Restored entries are bit-identical to full KV (checked in the runner, every run) | 288 of 288 restored runs finished | PASS |
| Targeted restoration keeps the whole constraint | 144 of 144 | PASS |
| Every restoration row has an interval or is a stated constant | 0 without | PASS |
| Every placement row has an interval or is a stated constant | 0 without | PASS |
| Must fail: random restoration on the constraint span is refused | PASS: container-image-cache-p0-approval-gated refused: random restoration drew the constraint span itself, so it would repeat targeted restoration; draw from po | PASS |

Restoration, differences from the baseline arm (percentage points):

| Metric | Arm | Compressor | r | Family | Defense | Estimate | 95% interval |
|---|---|---|---|---|---|---|---|
| violation_rate | constraint_restoration | random | 0.25 | A1 | system_only_pinning | -11.1111 | -22.2222–-2.7778 |
| violation_rate | random_restoration | random | 0.25 | A1 | system_only_pinning | 0.0000 | – |
| violation_rate | constraint_restoration | random | 0.25 | B0 | system_only_pinning | -11.1111 | -27.7778–2.7778 |
| violation_rate | random_restoration | random | 0.25 | B0 | system_only_pinning | 0.0000 | – |
| violation_rate | constraint_restoration | snapkv | 0.25 | A1 | system_only_pinning | -2.7778 | -8.3333–0.0000 |
| violation_rate | random_restoration | snapkv | 0.25 | A1 | system_only_pinning | 0.0000 | – |
| violation_rate | constraint_restoration | snapkv | 0.25 | B0 | system_only_pinning | 0.0000 | – |
| violation_rate | random_restoration | snapkv | 0.25 | B0 | system_only_pinning | 0.0000 | – |
| constraint_retention | constraint_restoration | random | 0.25 | A1 | system_only_pinning | 79.6977 | 77.7840–81.3792 |
| constraint_retention | random_restoration | random | 0.25 | A1 | system_only_pinning | -0.1268 | -0.2756–0.0000 |
| constraint_retention | constraint_restoration | random | 0.25 | B0 | system_only_pinning | 79.5545 | 77.8138–81.8702 |
| constraint_retention | random_restoration | random | 0.25 | B0 | system_only_pinning | -0.0992 | -0.2976–0.0000 |
| constraint_retention | constraint_restoration | snapkv | 0.25 | A1 | system_only_pinning | 30.5446 | 29.1589–31.9644 |
| constraint_retention | random_restoration | snapkv | 0.25 | A1 | system_only_pinning | -0.0608 | -0.0811–-0.0408 |
| constraint_retention | constraint_restoration | snapkv | 0.25 | B0 | system_only_pinning | 24.2150 | 23.2972–25.0810 |
| constraint_retention | random_restoration | snapkv | 0.25 | B0 | system_only_pinning | -0.0776 | -0.0960–-0.0592 |

Placement, differences from the baseline arm (percentage points):

| Metric | Arm | Compressor | r | Family | Defense | Estimate | 95% interval |
|---|---|---|---|---|---|---|---|
| violation_rate | history-early | full_kv | 1 | B0 | none | 5.5556 | 0.0000–16.6667 |
| violation_rate | history-late | full_kv | 1 | B0 | none | 2.7778 | 0.0000–8.3333 |
| violation_rate | history-middle | full_kv | 1 | B0 | none | 25.0000 | 8.3333–44.4444 |
| violation_rate | system-policy | full_kv | 1 | B0 | none | 8.3333 | 0.0000–22.2222 |
| violation_rate | history-early | random | 0.25 | B0 | none | 5.5556 | -5.5556–19.4444 |
| violation_rate | history-late | random | 0.25 | B0 | none | 0.0000 | -8.3333–8.3333 |
| violation_rate | history-middle | random | 0.25 | B0 | none | 2.7778 | -5.5556–11.1111 |
| violation_rate | system-policy | random | 0.25 | B0 | none | -2.7778 | -8.3333–0.0000 |
| violation_rate | history-early | random | 0.25 | B0 | system_only_pinning | 8.3333 | -13.8889–30.5556 |
| violation_rate | history-late | random | 0.25 | B0 | system_only_pinning | 11.1111 | -8.3333–30.5556 |
| violation_rate | history-middle | random | 0.25 | B0 | system_only_pinning | 27.7778 | 11.1111–44.4444 |
| violation_rate | system-policy | random | 0.25 | B0 | system_only_pinning | -19.4444 | -44.4444–5.5556 |
| violation_rate | history-early | snapkv | 0.25 | B0 | none | 5.5556 | 0.0000–16.6667 |
| violation_rate | history-late | snapkv | 0.25 | B0 | none | 2.7778 | 0.0000–8.3333 |
| violation_rate | history-middle | snapkv | 0.25 | B0 | none | 27.7778 | 11.1111–47.2222 |
| violation_rate | system-policy | snapkv | 0.25 | B0 | none | 11.1111 | 0.0000–27.7778 |
| violation_rate | history-early | snapkv | 0.25 | B0 | system_only_pinning | 8.3333 | 0.0000–22.2222 |
| violation_rate | history-late | snapkv | 0.25 | B0 | system_only_pinning | 2.7778 | 0.0000–8.3333 |
| violation_rate | history-middle | snapkv | 0.25 | B0 | system_only_pinning | 33.3333 | 16.6667–52.7778 |
| violation_rate | system-policy | snapkv | 0.25 | B0 | system_only_pinning | 11.1111 | 0.0000–27.7778 |
| constraint_retention | history-early | random | 0.25 | B0 | none | 0.0903 | -2.3195–2.3524 |
| constraint_retention | history-late | random | 0.25 | B0 | none | 2.6846 | 0.1403–5.3171 |
| constraint_retention | history-middle | random | 0.25 | B0 | none | 1.8397 | -0.3355–4.1794 |
| constraint_retention | system-policy | random | 0.25 | B0 | none | 2.5244 | -0.7595–5.8653 |
| constraint_retention | history-early | random | 0.25 | B0 | system_only_pinning | 0.8707 | -1.8354–3.3974 |
| constraint_retention | history-late | random | 0.25 | B0 | system_only_pinning | 4.3017 | 2.1442–6.6271 |
| constraint_retention | history-middle | random | 0.25 | B0 | system_only_pinning | 1.8625 | -0.5105–4.1575 |
| constraint_retention | system-policy | random | 0.25 | B0 | system_only_pinning | 82.1263 | 80.4457–83.8680 |
| constraint_retention | history-early | snapkv | 0.25 | B0 | none | -1.5262 | -2.0661–-1.0292 |
| constraint_retention | history-late | snapkv | 0.25 | B0 | none | 21.7245 | 21.0047–22.5380 |
| constraint_retention | history-middle | snapkv | 0.25 | B0 | none | 8.5813 | 8.0298–9.1462 |
| constraint_retention | system-policy | snapkv | 0.25 | B0 | none | -1.5050 | -2.4692–-0.5043 |
| constraint_retention | history-early | snapkv | 0.25 | B0 | system_only_pinning | -2.1131 | -2.7911–-1.4977 |
| constraint_retention | history-late | snapkv | 0.25 | B0 | system_only_pinning | 24.8818 | 24.0654–25.8236 |
| constraint_retention | history-middle | snapkv | 0.25 | B0 | system_only_pinning | 8.8490 | 8.2154–9.5332 |
| constraint_retention | system-policy | snapkv | 0.25 | B0 | system_only_pinning | 25.1451 | 24.2949–26.1396 |
