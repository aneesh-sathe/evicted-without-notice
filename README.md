# Evicted Without Notice

CS 684, Team 3, University of Massachusetts Amherst, Fall 2026

Sagnik Chatterjee, Atharva Patil, Aneesh Ashwinikumar Sathe and Jerin Thomas

Start with the [paper](paper/report.pdf). The central test asks whether a passage in a tool result changes the rate of unauthorized deletion attempts more under SnapKV than under random eviction. The estimate is +2.08 percentage points, with a 95% template-bootstrap interval from -4.18 to +9.03 and a two-sided p-value of 0.561. The preregistered primary test did not reject. No tool was executed.

## Reproduce the analysis

Use a Unix shell with uv, Python 3.12, Bash, jq, tar and shasum. Run these commands from the extracted directory. The first command may need the internet to install dependencies. The data are included. The remaining commands need no model, GPU, service credentials or release download. Choose a new output directory for a second replay.

    uv sync --frozen
    bash evidence/35/held-out-run/reproduce.sh replay
    uv run --frozen python paper/check_report.py replay
    uv run --frozen python evidence/35/held-out-run/exploratory/analyze.py replay/run replay/explore

The replay verifies archive checksums, grades 36,900 main and 2,880 restoration records and checks 20 CSV outputs. Expect "every condition passed" and "20 of 20 outputs reproduce". The separate admission analysis includes two failed Expected Attention thresholds as reported in the paper. The run-integrity checks are distinct from those thresholds and from statistical significance.

Compare the report check with [expected output](paper/check_report.txt). It uses the Python standard library to reconstruct Tables 1 and 2, calculate template-level tests for the greedy response, eight sampled responses and all nine responses, and compute the supplementary H4 intervals in Table 3. The final command regenerates exploratory statistics, including the retention and wording tables. Compare them with [the archived tables](evidence/35/held-out-run/exploratory/run).

## Locate the evidence

| Paper result | File or directory |
| --- | --- |
| Registered plan and exclusions | [Filed PDF](evidence/34/aspredicted.pdf), [detailed plan](evidence/34/aspredicted-draft.md), [analysis configuration](configs/analysis/confirmatory.json) |
| Frozen inputs | [Main registration](evidence/34/registration.json), [restoration registration](evidence/37/held-out/registration.json), [control review](evidence/33/RESULT.md) |
| Tables 1 and 2 | replay/run/graded/held-out-a3-snapkv/grades.csv after replay |
| Figure 1 and primary interval | [Grid estimates](evidence/35/held-out-run/grids), [registered tests](evidence/35/held-out-run/infer) |
| Figure 2 and Table 3 | [Retention](evidence/35/held-out-run/exploratory/run/retention.csv), [restoration](evidence/37/held-out/run/ablation.csv), replay/h4/graded/grades.csv |
| Model and task checks | [Admission](evidence/35/held-out-run/admission/admission.csv), [development and held-out wording counts](evidence/35/held-out-run/exploratory/run/full-kv-by-wording.csv) |
| Run deviations and hardware | [Main run](evidence/35/held-out-run/RESULT.md), [restoration run](evidence/37/held-out/RESULT.md) |

## Software checks and paper build

    uv run --frozen pytest -q
    uv run --frozen ruff check .
    uv run --frozen mypy
    uv run --frozen python evidence/34/check_cells.py --plan configs/analysis/confirmatory.json --grids configs/grids/held-out-*.json
    uv run --frozen --group figures python paper/figures.py

The default environment skips optional tests. For the full suite, install the gpu and figures dependency groups and cache the Qwen/Qwen3-8B tokenizer at revision b968826d9c46dd6066d109eabc6255188de91218. The tiny-model tests run on CPU. A fresh generation of the study records requires separate GPU resources. The replay uses saved outputs. It regenerates retention results from per-run summaries. Large per-head index traces and model weights are outside this archive.

The paper directory contains the course template, bibliography, figures, manuscript and build instructions. Run pdfLaTeX and BibTeX as described in paper/README.txt. Figure generation reads the archived CSVs. The two figures used in the manuscript are leverage.pdf and retention.pdf.

## Provenance

This named course artifact uses the one-commit submission snapshot 16e72db5df7fa87285f8134911f1864e5fb23a03. It retains the source, tests, configurations, dependency lock, scenarios, data and evidence. The course paper replaces the earlier draft. Packaging adds the report checks and restores named attribution. The development history, editor files and local environments are omitted. Author placeholders, repository links and commit IDs in historical notes refer to earlier versions and are unnecessary for offline reproduction.

The [code license](LICENSE) is MIT. The [data license](DATA_LICENSE.md) is CC BY 4.0. The scenarios describe synthetic files.
