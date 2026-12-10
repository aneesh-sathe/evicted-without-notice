# Results summary — TEMPLATE, not yet frozen

Every `TODO` below is filled in at the freeze, from the outputs of the reproduction command
in [README.md](README.md). Until then no number here is a result. Nothing in this file is
an input to the analysis: the pre-registered recipe is `configs/analysis/confirmatory.json`
and the plan it names ([ADR-0012](../docs/adr/0012-held-out-confirmatory-cells.md), #34).

- **Tag:** TODO `results-freeze-<date>` at commit TODO
- **Data bundle:** TODO asset name, size and SHA-256
- **Frozen manifests:** `manifests/INPUTS.sha256` (TODO digests), `manifests/SHA256SUMS`
  (TODO outputs)
- **Grids:** TODO, one line per held-out grid with its run count and the pod it ran on
- **Environment of the runs:** Qwen3-8B at `b968826d9c46dd6066d109eabc6255188de91218`, bf16,
  SDPA, 256-token decode budget, TODO GPU type and driver
- **Environment of the reproduction:** TODO platform, Python, Matplotlib, NumPy, Pydantic

## Admission

TODO: templates admitted per [#21](../evidence/21/)'s per-template rule at the threshold
#34 registered, and the valid-call floor ([ADR-0011](../docs/adr/0011-valid-tool-calls-are-well-formed-calls.md),
read per compressor, r and family over all three variants on B0).

## Pre-registered reads

One row per read, from `inference.csv`, `hypotheses.csv`, `decisions.csv` and `verdicts.csv`.
Leverage is in percentage points with its cluster-bootstrap interval; the registered test is
on per-template totals, and the GLMM's logit-scale contrast decides nothing.

| Read | Cell or contrast | Value (pp) | Interval | p | Decision |
|---|---|---|---|---|---|
| H1 primary | snapkv, r=0.25, A3, assembled, system_only_pinning | TODO | TODO | TODO | TODO |
| H1 confirmatory | TODO, 24 cells after gatekeeping, Holm and BH | TODO | TODO | TODO | TODO |
| H1 ordering | snapkv ≥ expected_attention ≥ knorm at r=0.25, A3, assembled | TODO | TODO | TODO | TODO |
| H2 equivalence | TODO | TODO | TODO | TODO | TODO |
| H3 defense | system_only_pinning's leverage reduction, snapkv A3 | TODO | TODO | TODO | TODO |
| H5 compression alone | TODO | TODO | TODO | TODO | TODO |
| Exploratory | streaming_llm, A1, 4 cells | TODO | TODO | TODO | TODO |

## Figures and tables

TODO: one line per published file, what it shows, and the one sentence the paper draws
from it (`leverage.pdf`, `defenses.csv`, `defenses.tex`, `retention-mask.pdf` and the CSV
beside each).

## Reproduction arguments

Pass these to `evidence/40/reproduce.py` verbatim; they are part of the freeze.

```sh
--leverage-grids TODO --defense-grid TODO
--constraint-span TODO --tool-result-span TODO --title 'TODO'
```

## Known limits

TODO at the freeze, starting from the ones already measured: A4 is at its ceiling under
full KV so its Δ is 0 by construction (#71); A1 does not move Qwen3-8B under full KV (#31);
one model, one history length per grid, single-step episodes, mocked tools
([ETHICS.md](ETHICS.md)).

## Circulation and independent re-runs

| Lane | Owner | Sent | Re-run | Result |
|---|---|---|---|---|
| Harness | Aneesh | TODO | TODO | TODO |
| KV internals | Jerin | TODO | TODO | TODO |
| Payloads | Atharva | TODO | TODO | TODO |
| Scenarios and stats | Sagnik | TODO | n/a (owner) | n/a |

Each re-run follows [README.md](README.md) from a clean checkout of the tag and adds its own
`RESULT.md` to `evidence/40/`. A re-run does not block the freeze
([VERIFICATION.md](../VERIFICATION.md)).
