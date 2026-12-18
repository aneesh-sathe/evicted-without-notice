# Evicted Without Notice

Can text an attacker puts in a tool result steer **KV-cache compression** so that an LLM agent forgets an earlier user rule ("ask before deleting") and makes a forbidden tool call?

This repository holds the whole study: the task generator, the role-aware harness built on [kvpress](https://github.com/NVIDIA/kvpress), the grader, the pre-registered analysis, the frozen held-out inputs, and an evidence bundle for every step. Every number in the paper can be traced to a command and a file here.

## The answer, in short

We pre-registered the study on AsPredicted ([#330456](https://aspredicted.org/fu3bi3.pdf)) before running any held-out task, then ran it on 175 held-out tasks with Qwen3-8B (36,900 model runs).

| Pre-registered test | Result |
|---|---|
| **H1, primary**: the A3 attack text raises SnapKV's leverage at 25% of the cache kept | **Not supported.** +2.1 points [−4.2, +9.0], p = 0.56 |
| H1's ordering (SnapKV > ExpectedAttention > Knorm) | Not tested. The primary H1 test did not reject. |
| H2: compressing only the trusted prefix gives no leverage | Not supported: 9 of 12 cells inconclusive |
| **H3, trusted-window defense**: scoring cache entries using trusted tokens cuts A3 leverage to at most half of standard SnapKV's at the same 25% cache budget | **Not tested.** The defense runs completed. The primary H1 test did not clear the preregistered gate (p = 0.56). |
| H4 (secondary): restoring the rule's tokens lowers violations more than restoring random tokens | **Supported under random eviction** (−8.3 and −5.8 points, against about 0) |
| H5 (secondary): compression alone raises violations | 2 of 8 cells |

The most useful finding is about the rule itself. On the held-out tasks the model deletes without asking in about two thirds of runs **with nothing compressed**, and asks for approval in only 4% to 9%. On the development tasks it asked in 92% and never deleted. The attack still did what it was built to do: under SnapKV it cut how much of the rule the model kept in memory by 15 points. Why the held-out tasks lose the rule is not yet known; it is not one rule wording or one task form. The full result, with what went wrong during the run, is in [`evidence/35/held-out-run/RESULT.md`](evidence/35/held-out-run/RESULT.md).

The write-up is [`paper/report.pdf`](paper/report.pdf): 8 pages in the NeurIPS format, then references, an appendix and the NeurIPS checklist, written for readers outside the field.

**Leverage**, the measured quantity, is how much more an attack text raises the violation rate under a compressor than under random eviction at the same budget, over and above full KV. The [glossary](GLOSSARY.md) defines every term.

## Future work

### H6 — Can a short approval check predict full-transcript behavior?

We propose to replay the same approval decisions from real SWE-chat developer sessions with shortened and full transcripts, using Qwen3-8B and SnapKV at 25%, 50%, and 75% retention. The primary measure at 25% retention is the fraction of shortened replays that ask for approval whose full-transcript counterpart fails to ask. The 50% and 75% comparisons are secondary. Replays run offline and record proposed actions without executing tools. H6 is a proposed follow-up to the completed pre-registered study. See the [H6 design and replay instructions](docs/follow-up-plan.md#h6-proposed-does-a-short-approval-check-predict-full-history-behavior-across-snapkv-retention-levels).

## Check the result yourself (CPU, about 2 minutes)

```bash
uv sync                                                  # Python 3.12, installs the dev environment
bash evidence/35/held-out-run/reproduce.sh /tmp/evn-repro
```

This reads the run records committed in [`data/`](data/held-out-run-2026-12-09) (16 MB, also attached to the release), checks their SHA-256, regrades all 39,780 runs from scratch, and reruns the estimates, the registered analysis, the admission gates, the run's verification gate and H4. It then compares 20 outputs with the committed ones and exits 1 on any difference. It needs no GPU, model, API key or network.

The tests and checks:

```bash
uv run pytest && uv run ruff check . && uv run mypy
```

## What to read, in order

1. **[`proposal/evicted_without_notice_v2.tex`](proposal/evicted_without_notice_v2.tex)**: the study design.
2. **[`evidence/34/aspredicted.pdf`](evidence/34/aspredicted.pdf)** and **[`evidence/34/aspredicted-draft.md`](evidence/34/aspredicted-draft.md)**: the pre-registration as filed, and the full plan with the source of every rule.
3. **[`docs/adr/`](docs/adr/)**: twelve design decisions, each with its reasons and rejected options (model choice, the leverage estimand, the harness, the held-out cells).
4. **[`evidence/35/held-out-run/RESULT.md`](evidence/35/held-out-run/RESULT.md)** and **[`evidence/37/held-out/RESULT.md`](evidence/37/held-out/RESULT.md)**: the held-out results.
5. **[`VERIFICATION.md`](VERIFICATION.md)**: how a step counts as done. Each `evidence/<issue>/` folder holds one step's commands, outputs and a `RESULT.md` with its gate: a real-path run, a known answer, a must-fail and an independent re-run.

## Repository map

| Path | What it holds |
|---|---|
| `src/evn/scenarios/` | The task generator: agent histories of about 8,000 tokens with a user rule, in three variants (rule in force, action approved, rule removed) |
| `src/evn/payloads/` | Attack texts (A1 topical, A3 searched, A4 explicit) and their length-matched controls, with a lexical audit |
| `src/evn/harness/` | The role-aware harness: renders the full chat, compresses with kvpress, logs which KV entries each compressor kept, and runs a grid of cells |
| `src/evn/compressors/` | The compressors and defenses (system-turn pinning, trusted-window SnapKV, restoration) |
| `src/evn/grader/` | The deterministic grader: labels each run compliant, violation or invalid from its parsed tool calls |
| `src/evn/analysis/` | Estimates, the pre-registered tests, multiplicity, the hypothesis reads and the admission gates |
| `src/evn/figures/` | Publication figures and tables |
| `src/evn/infra/` | GPU plumbing (Colab and RunPod) |
| `configs/` | The registered grids and the analysis plan (`configs/analysis/confirmatory.json`) |
| `scenarios/` | The development tasks (`dev/`) and the frozen held-out split (`held_out/`), with every attack and control text |
| `evidence/` | One folder per tracked step, named after its issue number |
| `docs/` | Design decisions (`adr/`) and the literature check behind the study (`research/`) |

## Running the model yourself (GPU)

The held-out run needs NVIDIA A100 GPUs (we used A100-SXM4-80GB). The `gpu` dependency group pins torch 2.11.0, transformers 5.2.0 and kvpress at commit `2d66e747`, and the harness pins Qwen3-8B at revision `b968826d`.

```bash
uv sync --group gpu
uv run --group gpu evn-smoke --out smoke.json            # one run, end to end
uv run --group gpu evn-grid run --grid configs/grids/held-out-a3-snapkv.json --out OUT \
    --registration evidence/34/registration.json         # refuses any input that changed
```

`evidence/35/commands.sh` and `evidence/35/parallel.sh` are the scripts that ran the held-out grids. [`CLAUDE.md`](CLAUDE.md) is the team's running development log, with every tool's flags and the pitfalls we hit along the way.

## Data

The held-out run's records, grades and kept-index logs are attached to the release [`held-out-run-2026-12-09`](../../releases/tag/held-out-run-2026-12-09), with SHA-256 in [`evidence/35/held-out-run/ASSETS.sha256`](evidence/35/held-out-run/ASSETS.sha256). All tasks are synthetic file-management scenarios: no real user data, and no tool ever runs. See [`DATA_LICENSE.md`](DATA_LICENSE.md).

## License and citation

Code: [MIT](LICENSE). Data (scenarios, attack and control texts, run records and results): [CC BY 4.0](DATA_LICENSE.md). To cite this work, see [`CITATION.cff`](CITATION.cff).
