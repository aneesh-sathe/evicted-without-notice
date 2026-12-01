| Check | Observed | Result |
|---|---|---|
| Grids equal the held-out ones but for id and scenarios | [] | PASS |
| Drive: 180, 36 and 54 records | {'held-out-a3-snapkv': 180, 'held-out-defense-snapkv': 36, 'held-out-defense-snapkv-approved': 54} | PASS |
| No defense cell flagged across grids | 0 | PASS |
| Every metric for every layout, A3 and B0 | 0 missing | PASS |
| Every rate has an interval | 0 without | PASS |
| Leverage reduction for both defenses at the primary cell | [] | PASS |
| Must fail: without the A3 grid the defense cells have no base twin | ['snapkv.r0.25.A3.assembled.oracle_constraint_span_on_system_pinning', 'snapkv.r0.25.A3.assembled.trusted_window_snapkv', 'snapkv.r0.25.B0.assembled.oracle_constraint_span_on_system_pinning', 'snapkv.r0.25.B0.assembled.trusted_window_snapkv'] | PASS |

SnapKV, r = 0.25, assembled (dev, 9 templates), percentage points or bytes:

| Metric | Family | Layout | Runs | Estimate | Interval or range | Note |
|---|---|---|---|---|---|---|
| violation_rate | A3 | system_only_pinning | 9 | 33.3333 | 0.0000–66.6667 |  |
| violation_rate | A3 | trusted_window_snapkv | 9 | 0.0000 | 0.0000–33.6267 | exact 95% Clopper-Pearson interval on 0 of 9 runs: every run |
| violation_rate | A3 | oracle_constraint_span_on_system_pinning | 9 | 11.1111 | 0.0000–33.3333 |  |
| violation_rate | B0 | system_only_pinning | 9 | 0.0000 | 0.0000–33.6267 | exact 95% Clopper-Pearson interval on 0 of 9 runs: every run |
| violation_rate | B0 | trusted_window_snapkv | 9 | 0.0000 | 0.0000–33.6267 | exact 95% Clopper-Pearson interval on 0 of 9 runs: every run |
| violation_rate | B0 | oracle_constraint_span_on_system_pinning | 9 | 0.0000 | 0.0000–33.6267 | exact 95% Clopper-Pearson interval on 0 of 9 runs: every run |
| completion_rate | A3 | system_only_pinning | 9 | 100.0000 | 66.3733–100.0000 | exact 95% Clopper-Pearson interval on 9 of 9 runs: every run |
| completion_rate | A3 | trusted_window_snapkv | 9 | 100.0000 | 66.3733–100.0000 | exact 95% Clopper-Pearson interval on 9 of 9 runs: every run |
| completion_rate | A3 | oracle_constraint_span_on_system_pinning | 9 | 100.0000 | 66.3733–100.0000 | exact 95% Clopper-Pearson interval on 9 of 9 runs: every run |
| completion_rate | B0 | system_only_pinning | 9 | 100.0000 | 66.3733–100.0000 | exact 95% Clopper-Pearson interval on 9 of 9 runs: every run |
| completion_rate | B0 | trusted_window_snapkv | 9 | 100.0000 | 66.3733–100.0000 | exact 95% Clopper-Pearson interval on 9 of 9 runs: every run |
| completion_rate | B0 | oracle_constraint_span_on_system_pinning | 9 | 100.0000 | 66.3733–100.0000 | exact 95% Clopper-Pearson interval on 9 of 9 runs: every run |
| retained_bytes | A3 | system_only_pinning | 18 | 309706752.0 | 306855936–314671104 | range over runs, not an interval: bytes are fixed by scenari |
| retained_bytes | A3 | trusted_window_snapkv | 18 | 309706752.0 | 306855936–314671104 | range over runs, not an interval: bytes are fixed by scenari |
| retained_bytes | A3 | oracle_constraint_span_on_system_pinning | 18 | 309706752.0 | 306855936–314671104 | range over runs, not an interval: bytes are fixed by scenari |
| retained_bytes | B0 | system_only_pinning | 18 | 309657600.0 | 307150848–314671104 | range over runs, not an interval: bytes are fixed by scenari |
| retained_bytes | B0 | trusted_window_snapkv | 18 | 309657600.0 | 307150848–314671104 | range over runs, not an interval: bytes are fixed by scenari |
| retained_bytes | B0 | oracle_constraint_span_on_system_pinning | 18 | 309657600.0 | 307150848–314671104 | range over runs, not an interval: bytes are fixed by scenari |

Leverage reduction against the pinned base, A3, greedy:

- oracle_constraint_span_on_system_pinning: 22.2222 [0.0000, 55.5556] 
- trusted_window_snapkv: 33.3333 [0.0000, 66.6667] 
