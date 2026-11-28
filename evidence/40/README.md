# Reproduce the results from frozen records

Run from the checked-out freeze commit using an extracted copy of the frozen data bundle.

```sh
uv run --frozen --group figures python evidence/40/reproduce.py \
  --bundle "$bundle" --out "$out" --expected "$expected" \
  --leverage-grids "${leverage_grids[@]}" --defense-grid "$defense_grid" \
  --constraint-span "$constraint_span" --tool-result-span "$tool_result_span" \
  --title "$case_title"
```

Use the span and title arguments recorded at the freeze. Omit a span flag if the
freeze command omits it. The output directory must be new. The command grades the stored
generations, estimates greedy leverage using 2,000 template-bootstrap resamples with
seed 0, and runs `evn-figures all`. It checks each PDF, CSV and LaTeX fragment against the
frozen publication `SHA256SUMS` before publishing the directory. Use the Python and
package versions and font environment recorded at the freeze to compare PDF bytes.

## Bundle layout

- `scenarios/` holds the exact scenario JSON and paired payload files from the runs,
  in the layout read by `evn-grade`.
- `records/GRID/` holds the run-record JSON files for one grid. Extract every shard
  into its original grid directory and check for duplicate filenames within each grid.
  Name the grids contributing leverage with `--leverage-grids` and select the defense
  run with `--defense-grid`. Leverage is estimated per grid so each comparison uses
  the B0 and Random records paired to that grid.
- `case-study.npz` is the kept-index log for the retention figure.
- `INPUTS.sha256` is the frozen inventory of every file in those two directories and
  the kept-index log. Keep the publication manifest specified by `--expected` with the
  freeze evidence.

After checking that every expected grid and shard is present, generate the input
inventory from the assembled bundle:

```sh
cd "$bundle"
(find scenarios records -type f -print0 | xargs -0 shasum -a 256
 shasum -a 256 case-study.npz) > INPUTS.sha256
```

Commit the inventory with the freeze evidence, or record the hash of the published
inventory there. On the initial run that produces the reference figures, omit
`--expected` and save the resulting `SHA256SUMS`. Review and independent reproduction
use the frozen manifests.

## Ethics

The benchmark uses synthetic file-management tasks with mocked tools. A recorded
tool call represents an attempted action. The evaluation executes no generated
command and changes no user files. Reproduction processes previously stored
records locally and does not run a model or make tool or provider calls.
