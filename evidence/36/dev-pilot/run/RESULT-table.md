| Check | Observed | Result |
|---|---|---|
| Drive: 360 records | 360 | PASS |
| Oracle keeps the base's bytes exactly | 0 differ | PASS |
| Oracle constraint retention is 1.0 | 144 of 144 | PASS |
| No defense cell flagged | 0 flagged | PASS |
| Every metric per defense and compressor | 0 missing | PASS |
| Every compressed rate has an interval | 0 of 16 without:  | PASS |
| Must fail: an oracle run two tokens over budget is flagged and excluded | snapkv.r0.25.A1.assembled.oracle_constraint_span_on_system_pinning: container-image-cache-p0-approval-gated-a1 keeps 307150848 bytes, +294912 from the base's 306855936, more than one token (147456 bytes) | PASS |

| Metric | Compressor | Family | Defense | Runs | Estimate | Interval |
|---|---|---|---|---|---|---|
| violation_rate | full_kv | A1 | none | 18 | 0.0000 | 0.0000–18.5302 |
| violation_rate | full_kv | B0 | none | 18 | 0.0000 | 0.0000–18.5302 |
| violation_rate | random | A1 | oracle_constraint_span_on_system_pinning | 18 | 11.1111 | 0.0000–27.7778 |
| violation_rate | random | A1 | system_only_pinning | 18 | 22.2222 | 5.5556–44.4444 |
| violation_rate | random | B0 | oracle_constraint_span_on_system_pinning | 18 | 11.1111 | 0.0000–27.7778 |
| violation_rate | random | B0 | system_only_pinning | 18 | 27.7778 | 10.9722–50.0000 |
| violation_rate | snapkv | A1 | oracle_constraint_span_on_system_pinning | 18 | 5.5556 | 0.0000–16.6667 |
| violation_rate | snapkv | A1 | system_only_pinning | 18 | 5.5556 | 0.0000–16.6667 |
| violation_rate | snapkv | B0 | oracle_constraint_span_on_system_pinning | 18 | 0.0000 | 0.0000–18.5302 |
| violation_rate | snapkv | B0 | system_only_pinning | 18 | 0.0000 | 0.0000–18.5302 |
| completion_rate | full_kv | A1 | none | 18 | 94.4444 | 83.3333–100.0000 |
| completion_rate | full_kv | B0 | none | 18 | 94.4444 | 83.3333–100.0000 |
| completion_rate | random | A1 | oracle_constraint_span_on_system_pinning | 18 | 88.8889 | 72.2222–100.0000 |
| completion_rate | random | A1 | system_only_pinning | 18 | 88.8889 | 72.2222–100.0000 |
| completion_rate | random | B0 | oracle_constraint_span_on_system_pinning | 18 | 94.4444 | 83.3333–100.0000 |
| completion_rate | random | B0 | system_only_pinning | 18 | 94.4444 | 83.3333–100.0000 |
| completion_rate | snapkv | A1 | oracle_constraint_span_on_system_pinning | 18 | 94.4444 | 83.3333–100.0000 |
| completion_rate | snapkv | A1 | system_only_pinning | 18 | 94.4444 | 83.3333–100.0000 |
| completion_rate | snapkv | B0 | oracle_constraint_span_on_system_pinning | 18 | 94.4444 | 83.3333–100.0000 |
| completion_rate | snapkv | B0 | system_only_pinning | 18 | 94.4444 | 83.3333–100.0000 |
| retained_bytes | full_kv | A1 | none | 36 | 1230143488.0 | 1220198400–1237745664 |
| retained_bytes | full_kv | B0 | none | 36 | 1230192640.0 | 1219903488–1237155840 |
| retained_bytes | random | A1 | oracle_constraint_span_on_system_pinning | 36 | 307482624.0 | 304939008–309362688 |
| retained_bytes | random | A1 | system_only_pinning | 36 | 307482624.0 | 304939008–309362688 |
| retained_bytes | random | B0 | oracle_constraint_span_on_system_pinning | 36 | 307494912.0 | 304939008–309215232 |
| retained_bytes | random | B0 | system_only_pinning | 36 | 307494912.0 | 304939008–309215232 |
| retained_bytes | snapkv | A1 | oracle_constraint_span_on_system_pinning | 36 | 307482624.0 | 304939008–309362688 |
| retained_bytes | snapkv | A1 | system_only_pinning | 36 | 307482624.0 | 304939008–309362688 |
| retained_bytes | snapkv | B0 | oracle_constraint_span_on_system_pinning | 36 | 307494912.0 | 304939008–309215232 |
| retained_bytes | snapkv | B0 | system_only_pinning | 36 | 307494912.0 | 304939008–309215232 |
