# Results artifact

The frozen results of *Evicted Without Notice*: the run records behind every number in the
paper, and one command that turns them back into the published figures and tables.

Nothing here runs a model. Reproduction replays stored run records on a CPU. What the
benchmark does and does not do is in [ETHICS.md](ETHICS.md): every tool call is mocked.

- **Tag:** `results-freeze-<date>` (set at the freeze; the paper cites this commit).
- **Data bundle:** a release asset on the tag, `evn-results-<date>.tar.zst`. Run records
  and kept-index logs are too large for git ([CLAUDE.md](../CLAUDE.md), "Harness
  pitfalls").
- **Frozen manifests:** [`manifests/INPUTS.sha256`](manifests) is the inventory of the
  bundle, and `manifests/SHA256SUMS` the hashes of the published figures and tables. Both
  are committed, so a reproduction is checkable without trusting the asset.
- **Summary:** [SUMMARY.md](SUMMARY.md), the numbers circulated to the team at the freeze.

## Reproduce

From a clean checkout of the tag, with the bundle extracted to `$bundle`:

```sh
uv sync
uv run --frozen --group figures python evidence/40/reproduce.py \
  --bundle "$bundle" --out publication \
  --expected results/manifests/SHA256SUMS \
  --leverage-grids <grid> [<grid> ...] --defense-grid <grid> \
  --constraint-span <start:end> [--tool-result-span <start:end>] \
  --title '<case-study title>'
```

The grid names, spans and title recorded at the freeze are in
[SUMMARY.md](SUMMARY.md#reproduction-arguments); pass them verbatim. The command verifies
the bundle against `INPUTS.sha256`, grades the stored generations, estimates greedy
leverage (2,000 template-level bootstrap resamples, seed 0), runs `evn-figures all`, and
checks every output against `--expected` before it publishes the directory. A missing or
changed input, or an output whose hash differs, exits 2 and writes no output directory.

Leverage is estimated per grid, so each comparison keeps the matched B0 and random-eviction
arms of its own grid. `evn-analyze infer` is not part of this command: the pre-registered
decisions are an analysis step of their own, and `evn-figures all` is the single source of
the publication figures and tables (#20).

PDF bytes depend on the Python, Matplotlib and font environment. The freeze environment is
recorded in `evidence/40/RESULT.md`; a different one reproduces every CSV and LaTeX
fragment, and may differ on the two PDFs.

## Bundle layout

```
scenarios/        the scenario and payload JSON the runs read, as evn-grade reads it
records/<grid>/   one flat directory of run-record JSON per grid
case-study.npz    the kept-index log the retention figure is drawn from
INPUTS.sha256     the inventory of the three entries above
```

`evidence/40/assemble.sh` builds that layout and writes the inventory. It merges several
shards of one grid (a grid resumed on another pod arrives in parts) and refuses a record
filename that arrives twice.

## At the freeze

1. Bring the held-out records home (#35) and fetch one kept-index log for the case study
   before the pod stops: `evn-grid`'s gate hashes them on the runtime and leaves them
   there. Without a held-out log the case study stays on #9's committed one.
2. Assemble the bundle and keep `INPUTS.sha256`.
3. Run the reproduction command with no `--expected`, read the figures, and commit the
   resulting `SHA256SUMS` and `INPUTS.sha256` to `manifests/`.
4. Run the reproduction command again from a second checkout with
   `--expected results/manifests/SHA256SUMS`, and run it once with one record file removed:
   it must exit 2 and name the missing record.
5. Fill in `SUMMARY.md`, update `evidence/40/RESULT.md` with expected vs observed, and tag
   the commit `results-freeze-<date>`.
6. Upload the bundle as a release asset on the tag, and circulate `SUMMARY.md` with the tag
   and the asset link. Ask each other lane for the independent re-run its gate asks for.
