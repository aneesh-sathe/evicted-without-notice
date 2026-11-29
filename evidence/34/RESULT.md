# Pre-registration cell cross-check (#34)

On main at `8b8e3cd5` with the checker applied, Python 3.12.11 and Pydantic
2.14.1, the committed provisional analysis plan and the six held-out grids
agreed on all 24 confirmatory cells. The supplied config currently marks
both A1 and A3 for SnapKV at r = 0.5, assembled, as primary. PR #94 leaves
that decision open, so treat the check as coverage evidence before filing.

```sh
uv run --frozen python evidence/34/check_cells.py \
  --plan configs/analysis/confirmatory.json --grids configs/grids/held-out-*.json
```

Two must-fail conditions passed. Removing one nonprimary cell from the supplied
plan produced one `runner only` line and exit 1. Omitting the A3 SnapKV grid
produced four `plan only` lines and exit 1. Ruff and mypy passed.

At filing, rerun with the approved plan and record the primary rows alongside
the registration PDF. The registration must also use the frozen inputs and
analysis commit. Those hashes and the private filing remain pending.
