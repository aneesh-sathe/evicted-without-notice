# Pre-registration checks before filing (#34)

The scenario split is frozen. The draft uses its verified manifest hash and
covers the eight grids planned for #35. The final registration JSON and
AsPredicted filing depend on the frozen payload and control files from #33 and
the approved analysis revision from #123.

## Scenario split and grid checks

On main at `9c00f5b6`, all 3,942 entries in `evidence/16/SHA256SUMS` passed
`shasum -a 256 -c -s evidence/16/SHA256SUMS`. The manifest's own SHA-256 is
`814b8549b91f17e68e1e0997b31d5b462499601637c7e108826b069fad2600a4`.

```sh
uv run --frozen python evidence/34/check_cells.py \
  --plan configs/analysis/confirmatory.json --grids configs/grids/held-out-*.json
```

The seven grid files on main matched all 24 confirmatory cells. The sole primary
was A3, SnapKV, r = 0.25, assembled, with system-only pinning. Repeating the
check with the plan from #123 (`675d6a52`) and all eight grid files from #125
(`4e6bbe95`) gave the same 24 cells and primary. All eight pointed at
`scenarios/held_out/8k`. The two defense grids have the following scope.

| Grid | Variant | Layouts |
|---|---|---|
| `held-out-defense-snapkv.json` | Approval-gated | Trusted-window and oracle |
| `held-out-defense-snapkv-approved.json` | Approved-action | Pinned base, trusted-window and oracle |

With the #123 plan and #125 grids, omitting `held-out-a3-snapkv.json` returned
exit 1 and reported four plan-only cells. Removing the assembled A1 Knorm
r = 0.5 cell from a temporary plan returned exit 1 and reported that runner-only
cell. These exercise both directions of the filing check.

## Analysis PR review

At #123 head `675d6a52`, the template-level test reproduced #32's p-values on
1,600 draws to within `2.22e-16`. The archived-bundle checker passed all 13
checks. A fresh greedy inference run against the three archived dev grades
groups reproduced all four committed CSVs byte for byte. All 256 focused
analysis and test-plan tests passed.

```sh
uv run --frozen pytest -q tests/analysis tests/contracts/test_testplan.py
uv run --frozen python evidence/34/analysis/agreement.py
uv run --frozen python evidence/34/analysis/check.py evidence/34/analysis/run
uv run --frozen evn-analyze infer --plan configs/analysis/confirmatory.json \
  --grades evidence/34/analysis/run/graded-31/grades.csv \
  --grades evidence/36/h3-dev-pilot/run/graded-base/grades.csv \
           evidence/36/h3-dev-pilot/run/graded-trusted-window/grades.csv \
  --grades evidence/34/analysis/run/graded-24-ea/grades.csv \
  --out /tmp/evn-34-independent-infer
diff -qr evidence/34/analysis/run/infer /tmp/evn-34-independent-infer
```

The review checked that the registered p-value uses template totals, that the
GLMM p-value is secondary, and that the H1 pairing regression covers a
template excluded from one compressor's grid. The #35 gate currently runs
per-grid `estimate`. The grouped `infer` command still needs to be wired into
#35 for its registered analysis read.

## Filing

1. Use a clean checkout containing the #33 freeze, the approved analysis
   revision, and all eight grid files. Rerun the cell check and both failure
   cases against the approved plan, and check the cell list in the final PDF.
2. Verify the split and payload manifests at that checkout. Use #35's eight
   grid paths with `evn-grid register` and record the approved analysis commit.
   Recompute the SHA-256 of the resulting registration JSON. The same grid
   paths and registration JSON go to #35.
3. Fill in the remaining hashes in the draft. Have a teammate cross-check the
   PDF's hashes and cell list against the tagged checkout, and commit the
   private AsPredicted PDF and its verification evidence.

## Filing checks (2026-12-06)

Claude ran these for Aneesh at main `2749936697235223da2b22dddfe4b2feb7062f48`. That checkout holds
#33's freeze (`33c5d2ba`), #123's analysis code and plan, and the eight grid files with their
`excluded_templates` (#152).

- `check_cells.py` with the plan and all eight grids: 24 confirmatory cells match, and the
  primary is A3, SnapKV, r = 0.25, assembled, system-only pinning. Without
  `held-out-a3-snapkv.json` it exits 1 and lists the four plan-only cells. With a plan missing
  the assembled A1 Knorm r = 0.5 cell it exits 1 and lists that runner-only cell.
- `evn-grid register` with the eight grids and analysis commit `27499366` wrote
  `registration.json`: 9,877 files, the eight grids and all 9,869 files under
  `scenarios/held_out/8k`. `evn-validate --kind registration` passes, and the file's SHA-256 is
  `c989b101c1860016e9d6ec8c8a5028250db422709296e91fcb3ced5d9a7f2ef8`.
- `evidence/35/check_gate.py preflight registration.json configs/grids/held-out-*.json`: every
  grid's inputs match the registration, and a changed generated payload stops `evn-grid run`
  with exit 2 before the model loads.
- The split and payload manifests verify in a clean clone (`evidence/33/RESULT.md`, Freeze).

## Re-registration (2026-12-07)

Before filing, Aneesh had Claude settle three points the audit found (`aspredicted-filing.md`
questions 5, 6 and 8): the admission gates now have a command, `evn-analyze admission`, and a
stated outcome (a failed gate stops no analysis); an H2 cell with no violations in any arm is
read on exact Clopper-Pearson bounds instead of as inconclusive; and Q8 now discloses #121's
sampled-outcome result. The code change makes `8d1fc6da8b94f94fca825bd9e4f7fc46556772d8` the analysis commit.

- `evn-grid register` with the same eight grids and that commit wrote a `registration.json` whose
  9,877 file hashes equal the 2026-12-06 file's; only `analysis_commit` changed. `evn-validate
  --kind registration` passes, and the file's SHA-256 is now `a232e7630bf2c51daf57edbd5e0355cb0fc6beb0e635294d338f424466bf411f`.
- `check_cells.py`: 24 confirmatory cells match, primary unchanged. `check_gate.py preflight`:
  every grid's inputs match, and the must-fail still stops `evn-grid run` with exit 2.
- `analysis/commands.sh` rerun on the new code: 13 of 13 checks pass, and `inference.csv` and
  `hypotheses.csv` from both reads equal the committed ones apart from file paths, since no dev
  H2 cell is silent.
- `evn-analyze admission` on #31's grades reproduces #31's gate numbers (`admission/`).

## Filed (2026-12-08)

Aneesh filed the pre-registration on AsPredicted as **#330456**, with all four authors, pre-registered on
2026/12/08 18:47 (PT), that is 2026-12-09T02:47Z. Its authors are anonymised for blind review, and the
record is private until the team makes it public. The PDF is `aspredicted.pdf` (SHA-256 `8c9ac467a3fcf9daf3689c0f18c6cbcda61f697426d0260aee8c667202f72143`),
also at https://aspredicted.org/fu3bi3.pdf.

Claude checked its text for Aneesh against `aspredicted-filing.md` on `main` (`276d46fa`). After
normalising the PDF's ligatures, all eight answers match word for word, including the registration
hash `a232e763...` and the plan commit `a427019f`.

An earlier attempt, #330452 (18:39 PT), lost question 6's exclusion rule and question 8's
held-out disclosure and hashes when it was trimmed, and its title was cut at 80 characters. It was
never approved by every author. #330456 replaces it, and no held-out run started before either.

Still to do (the original plan): a person files the draft on AsPredicted, and a teammate checks the PDF's hashes and
cell list against this checkout. Then the PDF and that check get committed here.
