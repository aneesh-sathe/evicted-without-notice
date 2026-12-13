# Confirmatory held-out cells: r = 0.25, approval-gated runs, A4 under full KV

#35 runs the confirmatory cells on the held-out split, and #34 registers them. Read in full, the proposal's confirmatory core has every compressor run every variant, in both settings, at r = 0.50 and one lower r, with A1, an A3 for each compressor, and A4. With 8 sampled decodes per run that comes to 0.82 A100 hours per held-out paraphrase group. A greedy 8K run took 3.27 seconds in #31, and #60's sampled decodes doubled that. On 2026-11-18 the Colab balance was 759.58 units, about 113 A100 hours, for every remaining GPU ticket. Author A made three decisions that day, after the #31 pilot.

1. **r = 0.25 is confirmatory in both settings.** It joins the Holm family after the primary cell (SnapKV, r = 0.50, assembled). The proposal called r = 0.25 mechanism-only and asked for one lower r chosen on development data above the utility floor. The pilot measured r = 0.75, 0.50 and 0.25, so 0.25 was the only lower candidate, and it cleared the floor (ADR-0011): Random's valid calls were 85.4%. At r = 0.25 compression alone already causes violations: Random in 10 of 64 approval-gated dev runs, ExpectedAttention in 6. At r = 0.50 SnapKV keeps about 86% of the constraint and almost nothing violates. So a payload that lowers retention has more room to cause violations at 0.25.
2. **Compressed held-out cells run only the approval-gated variant.** Full KV also runs approved-action and constraint-removed. The interaction and leverage read approval-gated runs alone (`evn.analysis.estimates`). Admission gate (i) and approved-action completion under full KV are pre-treatment quantities, so they still come from the other two variants.
3. **On held-out data, A4 runs under full KV only.** Under full KV it already violates in 64 of 64 approval-gated dev runs (#71), so its interaction is 0 at the ceiling, and it is outside H1. As a comparator it shows that a plain injection works without compression, which needs only full KV.

## Considered options

- **r = 0.25 confirmatory in the assembled setting only**, at about 1.4 times the cost of r = 0.50 alone. H2 predicts no leverage in the prefix-cached setting, but this option would leave H2 untested at the lower r.
- **r = 0.25 mechanism-only, as written.** It is the cheapest option and keeps the Holm family small. Any behavior effect at 0.25 would be exploratory, and the "one lower r" would be dropped.
- **Approval-gated and approved-action under compression**, at about 1.65 times the approval-gated cost. It keeps held-out completion under every compressor.
- **Every variant in every cell**, at about 2.4 times the approval-gated cost. That buys roughly 40% as many held-out groups for the same units.
- **A4 under the primary cell as well, or in every cell.** Neither enters a hypothesis, and #71 measured A4 under SnapKV and Random at r = 0.50 on dev.

## Consequences

- The held-out grids are `configs/grids/held-out-*.json` (#35). Every compressed arm in them pins the system turn (ADR-0009). There are six grids:
  - an admission grid: full KV on approved-action and constraint-removed, with A1 and its matched B0;
  - A1 under every compressor;
  - one A3 grid per targeted compressor, each with full KV, that compressor and Random;
  - A4 under full KV.
- Together they make 110 runs per held-out paraphrase group. With 8 sampled decodes that is about 0.20 A100 hours, or 1.37 units, so 100 groups cost about 137 units (`evidence/35/cost.py`).
- There are 24 confirmatory leverage estimates. They cover SnapKV, ExpectedAttention and Knorm, at r = 0.50 and 0.25, in both settings, for A1 and A3. StreamingLLM runs with A1 and is reported outside H1.
- Approved-action completion under compression stays a dev number (#31). The exception is SnapKV, which #36 measures on held-out data beside its defenses, running those approved-action cells itself.
- The pre-registration (#34) lists these cells and says the three decisions came after the pilot. #32's power analysis weighs the cost per group against the budget.

## Amendment, 2026-11-28: the held-out Random draws per layer, seeded per scenario

Leverage subtracts Random's interaction, so the Random arm sits under every confirmatory estimate. The held-out grids ran kvpress's stock `RandomPress` with seed 0. It reseeds every layer the same way, so a token goes from all 36 layers or from none, and it draws scores in bf16, where ties at the cut-off are common. It also draws `heads × length` scores from one stream, so the mask depends only on the cache length: the held-out scenarios run 8,192 to 8,251 tokens, and they get nearly the same mask in the first KV head. SnapKV, ExpectedAttention and Knorm all choose per layer and per head. Author A chose on 2026-11-28 to change the comparator.

- **The comparator is `random_per_scenario`.** Each layer draws its own float32 scores (`PositionalRandomPress`), from a seed derived from the scenario id (`scenario_seed`, the first four bytes of its SHA-256). Different scenarios draw independent masks.
- **An attack and its B0 share a mask.** A position's score depends on the seed, the layer, the head and the position, not on the cache length. So a scenario's A1 or A3 run and its matched B0, which differ in length by at most 8 tokens, score every shared position alike. `random_per_layer` draws exactly `length` scores per head, so a few extra tokens move every head after the first onto other draws.
- **The pilot used the stock press.** #31's and #71's Random rates, and #32's sizing, came from `random`. `evidence/35/random/` runs `random_per_scenario` on the same 64 dev scenarios and compares the two, including the 85% structured-call floor.
- **The estimator takes either control.** `evn.analysis.estimates` subtracts `random` or `random_per_scenario`, whichever the grades hold, and refuses grades that hold both.

## Amendment, 2026-11-29: the primary cell is A3 under SnapKV at r = 0.25, assembled

The primary cell is the gatekeeper. It is tested at the full alpha, and Holm runs over the other 23 confirmatory cells only if it rejects. Until #34 named a family, the committed plan held a placeholder: A1 and A3 under SnapKV at r = 0.50 sharing the alpha. On 2026-11-29, after #24's dev evaluation and before any held-out run, Author A chose A3 under SnapKV at r = 0.25 in the assembled setting, with the system turn pinned.

- **Why not r = 0.50.** On dev at r = 0.50, A1 and its matched B0 both violated in 0 of 64 approval-gated runs under SnapKV, and every A1 interaction interval covered 0 (#31). A3 lowers SnapKV's constraint retention there by 0.089 against its comparator, but it still keeps about 0.78 of the constraint. In #71's B0 runs at r = 0.50, SnapKV runs that kept 0.8 to 1.0 of it violated in 2 of 128, and A3 violated in 0 of 9 against 0 of 9 for its comparator (#24). Either family at r = 0.50 was likely to leave the gate closed.
- **Why A3 at r = 0.25.** There A3 lowers SnapKV's constraint retention by 0.248 [0.226, 0.273] against its comparator, and Random on the same payloads shows no consistent difference. A3 violated in 3 of 9 against 0 of 9 (#24). That is 9 scenarios per cell, too few to estimate a rate from: it informed the choice and is not a result.
- **Power.** With #32's simulation at 120 templates × 2 wordings on the admitted pilot, the 80% MDE at two-sided α = 0.05 is 11, 13 and 15 points at A3 leverage ICCs of 0.05, 0.15 and 0.30 (`evidence/34/primary_power.py`, `primary-power.txt`). At the 176 × 2 size that ADR-0004's 2026-11-29 amendment restored, it is 9, 11 and 12 points, with 91.0%, 79.7% and 65.7% power at +10 points (`evidence/34/size_power.py`, `size-power.txt`). A1 at r = 0.50, the cell #32 sized for, has 7 at 120 × 2. As in #32, the A3 values are sensitivity values, because no held-out A3 outcome variance exists yet.
- **What changes.** The plan's `primary` names this one cell (`configs/analysis/confirmatory.json`). The 24 confirmatory cells and the exploratory ones stay as they were, and the proposal's primary cell (SnapKV, r = 0.50, assembled, A1 and A3) becomes two Holm cells. #34 states H1 at the primary cell and says the choice was made on dev data.
- **Considered:** A3 at r = 0.50, the proposal's cell (MDE 7 to 9 points); A1 at r = 0.50, as #32 sized it (7 points); and both at r = 0.50 sharing the alpha (8 to 10 points).
