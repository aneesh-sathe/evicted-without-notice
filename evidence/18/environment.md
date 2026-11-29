# Environment for the issue #18 gate run

- **Repo commit.** `run/commit.txt`. The first run was on branch `issue18`; the run that
  added the per-template spread conditions on 2026-11-27 was on `issue-18-template-spread`,
  and `commands.sh` rewrites the whole bundle, so every number here comes from that one run.
- **No GPU and no model, and none is needed.** The estimator reads the grader's labels out of a
  CSV; the grader reads a scenario and a run record and returns a label. Nothing in this ticket
  calls a model, so the gate runs on the default dev environment, with no `gpu` group and no CUDA.
- **Where the run records come from.** They are simulated, by design: the estimator's known-answer
  check needs data whose true leverage is fixed before the run, which no model run can provide.
  `evn-analyze simulate` draws them from a template random intercept plus additive cell effects
  (`src/evn/analysis/simulate.py` states the model), writes them as real `Scenario`, `Payload` and
  `RunRecord` contract files, and records the planted answers in `truth.csv`. The generations in
  those records are the dummy agents' own text (`evn.grader.dummies`), in Qwen3's tool-call format,
  so the chat parser, the equivalent-action list and the label table all run on the way to a rate.
  `run/validate-*.txt` shows the written files loading and round-tripping byte-identically.
- **What the simulation does not exercise.** No attention backend, no compressor, no tokenizer and
  no model revision: a simulated record's `cell` names a compressor but nothing compressed
  anything. This gate therefore proves the estimator and its intervals, not that any compressor
  moves a violation rate. The real rates arrive with the grid in #31 and after; grading them and
  estimating from them needs no new code, only `evn-grade grade` followed by `evn-analyze
  estimate`.
- **Local machine.** macOS 26.5 (build 25F71) on arm64 (Apple silicon), uv 0.11.19,
  Python 3.12.11.
- **Software.** pydantic 2.14.1 from `uv.lock`'s default group (`run/versions.txt`).
- **Determinism.** Every number in this bundle is reproducible from the committed scripts: the
  simulation's draw is fixed by the plan and its seed, the per-template offsets by the seed and the
  template index, and the bootstrap by its own seed.
  `run/sha256-outputs.txt` holds the hashes of the CSVs an independent re-run should match, and
  `run/sha256-truth.txt` those of the plan and the planted answers. The 12,000 run records and
  1,400 scenario and payload files the run wrote are reproducible from `plan.json` and were
  deleted after the comparison rather than committed; `run/sha256-records-of-records.txt` keeps a
  single hash over all 6,000 records of the main draw.
