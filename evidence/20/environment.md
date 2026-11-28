# Environment for the issue #20 gate run

- **Repo commit.** `run/commit.txt`, on branch `issue-20-figures`. `commands.sh` rewrites the
  whole bundle, so every number and every figure here comes from one run of it.
- **No GPU and no model, and none is needed.** Every input is a file the grader or the analysis
  already wrote: `estimates.csv`, `grades.csv`, run records and a kept-index log. The figures read
  them and draw. The `figures` group installs matplotlib and nothing else; a plain `uv sync`
  leaves it out, and the eight tests that need it skip.
- **Where the records come from.** Simulated, by design: the gate asks for figures drawn from
  records with planted effects, because a figure can only be checked against an answer known
  before the run.
  - The **leverage figure**'s effects are `evn-analyze simulate`'s own, 15, 5 and 0 points on
    SnapKV, ExpectedAttention and Knorm. `evidence/18` showed the estimator reads them back; this
    gate checks that the figure draws what the estimator wrote, to the last digit.
  - The **defense table** and the **planted mask** need what that simulator does not plant:
    approved-action runs, defenses, retained bytes and kept indices. `evidence/20/plant.py`
    writes them, over the committed dev scenarios, with the dummy agents' own generations.
    `evn-grade grade` labels every one, so the chat parser, the equivalent-action list and the
    label table all run on the way to the table.
- **What the stand-in skips.** Three things, each stated where it matters.
  - A planted record's text is the scenario's committed B0 payload whatever family its cell
    names, so no attack text was written for this bundle. The planted effect is which dummy agent
    acted. Nothing in the defense table reads payload text.
  - `plant.py` writes its kept-index log with numpy, because `evn.compressors.kept.KeptIndexLog`
    needs torch. The reader is pinned against the real writer by a test that reads a committed log
    from #9's A100 run instead (`tests/figures/test_figures.py`).
  - No compressor ran. A record's `cell` names one and nothing compressed anything.
- **One real input.** The case-study mask is a real Qwen3-8B kept-index log from #9's A100 run,
  committed at `evidence/9/run/gate-out/kept/`: 36 layers, 8 KV heads, 1,199 context positions,
  SnapKV at r = 0.5. Its constraint span, 525:532, is read out of the matching oracle-pinned run's
  own pins, which is what that defense pins. So the figure a reader looks at is of real model
  behaviour, without this ticket needing a GPU.
- **Local machine.** macOS 27.2.1 (build 26B131) on arm64 (Apple silicon), uv 0.11.19,
  Python 3.12.11.
- **Software.** matplotlib 3.11.2 from the `figures` group, numpy 2.5.4 and pydantic 2.14.1 from
  the default groups (`run/versions.txt`).
- **Determinism.** Matplotlib stamps a PDF with the time it was written, which would make every
  re-run differ; `evn.figures.style.save` clears that field, and the gate proves it by generating
  every figure twice into different directories and comparing hashes (`run/sha256-again.txt`).
  Nothing else in a figure depends on the clock, the locale or a dictionary's order: the font is
  fixed, the compressor and setting orders are constants, and every sidecar CSV is written in the
  order the figure drew.
