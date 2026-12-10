# Environment for the issue #19 gate run

- **Repo commit.** `run/commit.txt`, on branch `issue-19-inference`. `commands.sh` rewrites the
  whole bundle, so every number here comes from one run of it.
- **No GPU and no model, and none is needed.** The model in this ticket is a GLMM over the
  grader's labels, fitted on the CPU in numpy; the grader reads a scenario and a run record and
  returns a label. Nothing here calls Qwen3-8B, so the gate runs on the default dev environment,
  with no `gpu` group and no CUDA.
- **Where the run records come from.** They are simulated, by design: a known-answer check needs
  data whose true value is fixed before the run, which no model run can provide. Two draws are
  used, for two different reasons.
  - `evn-analyze simulate` plants effects on the **probability** scale and writes real `Scenario`,
    `Payload` and `RunRecord` files, which `evn-grade grade` then labels. That is the drive: the
    committed command line a teammate would run.
  - `evidence/19/plant.py` plants on the **logit** scale, which is the scale this recipe
    estimates on, and grades every draw in memory through `evn.grader.grade.grade_record`. Under
    probability-additive planting with a template random intercept there is no single logit
    interaction to recover, because it varies by template; that is the artifact `scale.py`
    demonstrates on purpose, so it cannot also be the planting a coverage study of the logit
    quantity uses.
  Both draws build their records the same way, with the dummy agents' own generations
  (`evn.grader.dummies`) in Qwen3's tool-call format, so the chat parser, the equivalent-action
  list and the label table all run on the way to a rate.
- **What the stand-in skips.** The coverage, false-positive and scale studies call `infer` in
  memory rather than through `evn-analyze infer`, so they skip the two CLIs and the CSV
  round-trip; that is what makes 4,000 replicates affordable, and `run/infer.txt` drives the same
  function through the command line on the committed path. `evidence/18/coverage.py` records the
  same stand-in for the bootstrap.
- **What no simulation exercises.** No attention backend, no compressor, no tokenizer and no model
  revision: a simulated record's `cell` names a compressor but nothing compressed anything. This
  gate proves the inference recipe and its error rates, not that any compressor moves a violation
  rate. Real labels arrive from the held-out grids (#35); reading them needs no new code, only
  `evn-grade grade` followed by `evn-analyze infer --plan configs/analysis/confirmatory.json`.
- **Local machine.** macOS 27.2.1 (build 26B131) on arm64 (Apple silicon), uv 0.11.19,
  Python 3.12.11.
- **Software.** numpy 2.5.4 and pydantic 2.14.1 from `uv.lock`'s default groups
  (`run/versions.txt`). No dependency was added for this ticket: the model, the exact null
  distribution and both multiplicity procedures are numpy and the standard library.
- **Determinism.** Every number in this bundle is reproducible from the committed scripts. The
  logit draw is fixed by its plan and seed, the replicate loop by `range(replicates)`, the
  simulation's draw by its own plan and seed, and the bootstrap by its seed. The fit itself has no
  randomness: the Newton step and the golden-section search over the two variance components make
  a fixed number of evaluations at fixed points. `run/sha256-outputs.txt` holds the hashes of the
  CSVs an independent re-run should match. The 9,600 run records and 960 scenario and payload files
  the drive wrote are reproducible from `sim/plan.json` and were deleted after the run rather than
  committed.
