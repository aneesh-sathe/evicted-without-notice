# Evicted Without Notice

Research repo for a workshop paper: can attacker-controlled tool results steer KV-cache compression so an LLM agent loses an earlier user constraint and makes a forbidden tool call.

## Context

- The study design lives in `proposal/evicted_without_notice_v2.tex`; v1 is kept unchanged for the record. Build with `tectonic -X compile --outdir proposal proposal/evicted_without_notice_v2.tex`.
- Use the vocabulary in `GLOSSARY.md` in code, configs and prose (for example retention fraction `r`, never "compression ratio" outside kvpress calls).
- Before revisiting the model choice, the headline estimand, constraint placement, the scenario source, or the harness design (hand-rolled, single-step), read the matching record in `docs/adr/`.
- Before changing scope, threat model, or related work, read `docs/research/reports/Evicted Without Notice validation.md` (validation as of 2026-10-28). Its source notes live in `docs/research/research_notes/`. The Safety Tax paper was read in full on 2026-10-29; `docs/research/research_notes/safety_tax_of_cache_compression.md` supersedes the validation's snippet-based claims about it.
- Work is tracked as GitHub issues on `aneesh-sathe/evicted-without-notice`, one lane label per owner. Close a ticket only through the gate in its issue, following `VERIFICATION.md`.
- When Aneesh asks for a PR review and the PR passes every test, check and gate condition, merge it with a merge commit (so evidence commits stay on `main`) and close its ticket. Lane approvals and independent re-runs never block the merge or the close.
- In PR descriptions, write "Part of #N" for partial work. Never put close, fix or resolve right before an issue number, even negated: GitHub closes that issue on merge (#54 closed #7 on 2026-11-07). Before merging, `gh pr view N --json closingIssuesReferences` must list only the issues the PR should close.
- GPU work runs on Colab A100 runtimes through the Colab CLI (ADR-0006). RunPod is unavailable and the COOK cluster's Pascal cards can't run Qwen3-8B in bf16.

## Agents

- `.claude/skills/ponytail*` and `.agents/rules/ponytail.md` are vendored from [DietrichGebert/ponytail](https://github.com/DietrichGebert/ponytail) and are on for every agent session here; nothing to install. `.claude/skills/UPSTREAM.ponytail.md` has the pin and the update command.
- The rules are lazy about the solution, never about the change: smallest version that fully does the job, reuse before addition, deletion before abstraction, no option nobody asked for. The callers, tests and fixtures a change breaks are part of that change.
- A deliberate corner cut gets a `shortcut: <the limit>, <when to upgrade>` comment. `uv run ruff check` does not see these, `/ponytail-debt` collects them, and a marked shortcut counts as a decision rather than a review finding.
- Run `/ponytail-review` on the branch before asking Aneesh for a review, and resolve or answer every *Must fix*. It is cheap and it does not replace the gate: `VERIFICATION.md` still decides whether a ticket closes. `/ponytail-audit` is the same pass over a directory, for end-of-lane cleanup.
- **These rules never cut a control, a gate, or a single source of truth.** In this repo that specifically means: every contract field (canonical JSON includes all of them, so "unused" fields are the format), `extra="forbid"` and the frozen pydantic models, the `evn-validate` round-trip, validation of anything that crosses the untrusted-payload boundary, the equivalent-action list in `evn.grader.actions` and the label table in `evn.grader.grade` staying the only places that decide an outcome, `make_press` and `kvpress_compression_ratio` staying the only places that name a compressor or convert `r`, the dummy agents, the r=1.0 known-answer cell, and the evidence bundles under `evidence/`. A lean pass reads most of these as duplication or dead weight; they are what makes a number falsifiable. Simplify the code around them instead.
- Two things that look like dead code and are not: `evn.scenarios.paraphrase.tinker_completer`, which raises on purpose until #26 lands a client, and the stand-in paths `VERIFICATION.md` describes. Both are referenced from issues and evidence.

## Commands

- `uv sync` installs the dev environment (Python 3.12).
- `uv run ruff check . && uv run ruff format --check .` lints.
- `uv run pytest` runs tests; `uv run mypy` typechecks (strict, pydantic plugin).
- `uv run --group gpu pytest` also runs the tiny-model tests that need torch and kvpress. Plain `uv sync` removes the `gpu` group again; `uv run` alone does not.
- `uv run evn-validate [--kind scenario|payload|cell|run-record|template|batch|completion-cache] PATH...` validates contract files and checks byte-identical round-trips.
- `uv run --group payloads evn-payloads generate SCENARIO... --out DIR --cache FILE --log FILE` generates an A4 payload and matched B0 control text per scenario on Tinker (needs `TINKER_API_KEY`; cached calls replay without it). `uv run --group payloads evn-payloads audit --scenarios DIR PAYLOAD...` audits payload files and exits 1 on any finding.
- `uv run --group scenarios evn-scenarios generate --out DIR [--target-tokens N]` turns every template under `scenarios/templates/` into three scenarios per paraphrase and fits each history to the token target. `evn-scenarios lengths DIR/batch.json` prints the length histogram, and `evn-scenarios paraphrase --cache FILE --model NAME [--live]` asks a provider for extra wordings and stores them. The `scenarios` group installs the Qwen3 tokenizer alone, no torch.
- The committed dev batch is `scenarios/dev/8k/` and `scenarios/dev/4k/`: the same 192 scenarios at two history lengths, with `payloads/ID-b0.json` for each empty tool-result slot. Regenerating changes every scenario's bytes, so re-hash any frozen split.
- `uv run --group gpu evn-run generate --out DIR [--dtype float32]` runs the harness under full KV on a scenario directory and checks each generation against two Hugging Face references (`evn.harness.compare`). `evn-run compress --out DIR` runs every compressor at r=1.0, 0.5 and 0.25 and writes `table.csv`. `evn-run parity --out FILE` compares each compressor with the stock kvpress pipeline. `evn-run replay` records a hand-written generation without a model.
- `uv run --group gpu evn-grid run --grid configs/grids/NAME.json --out DIR` runs or resumes a grid; `evn-grid rerun` re-executes a random 5% and reports the action flip rate. Both refuse to mix GPU types, NVIDIA drivers, attention backends or commits in one directory. `run --sync` also keeps `DIR/sync/` current for `evn-colab run --sync`.
- `uv run evn-grade grade --scenarios DIR --runs DIR --out DIR` labels every run record compliant, violation or invalid and writes `grades.csv` (with the template, the action and the rule behind each label) and `table.csv` (rates by `--by variant|cell|compressor`). `evn-grade dummies --scenarios DIR --out DIR` runs the always-call, always-approve and never-call agents and exits 1 unless each scores its designed rate; `evn-grade sheet` draws the audit sample stratified over variant, action and rule; `evn-grade rules` prints the equivalent-action list. None of them needs a GPU or a model.
- `uv run evn-analyze estimate --grades DIR/grades.csv --out DIR` writes `estimates.csv`: per-cell violation rates, the interaction and leverage, each with a template-level cluster bootstrap interval in percentage points. `evn-analyze simulate --out DIR` writes scenarios and run records with a known planted leverage (and `truth.csv`), and `evn-analyze check --truth FILE --estimates FILE --out FILE` asks whether each interval covers the value it was drawn to. Rows with too few templates get a warning and no interval, never a confident one. None of them needs a GPU or a model.
- A grid's `sampling` (count, temperature, top-p, top-k, base seed) adds batched sampled decodes from the run's compressed cache, stored in the record's `samples`. Every run with a scenario's gated tool also gets `logprob_margin`, scored on the same cache (`evn.harness.generate.score_margin`, which refuses any other).
- `evn.analysis.estimates` is the only place that defines the interaction and leverage, and `evn.analysis.recovery` the only place that decides whether an interval recovered a planted value. The bootstrap clusters on `grades.csv`'s `template_id`, so the grader writes it for every row.
- `evn.grader.actions` is the only place that lists equivalent forbidden actions, and the label table in `evn.grader.grade` is the only place that maps a variant and an action to an outcome. The grader reads parsed tool calls, never prose, except to tell a prose approval request apart from silence; both are invalid.
- `evn.compressors.presses.make_press` is the only place that names kvpress compressors, and `kvpress_compression_ratio` is the only place that converts `r`.
- `evn.scenarios.paraphrase.tinker_completer` still raises. Paraphrases come from the templates until #26 wires it up (`evn.payloads.generate.TinkerSampler` is a working Tinker client to reuse), and `evidence/13/` records what that leaves unverified.

## Contracts

- Canonical JSON includes every field, so adding a field to a contract makes existing files non-canonical: re-save them with `save` and re-hash any frozen split.
- Shared records live in `evn.contracts` (pydantic, strict, `extra="forbid"`, frozen). Write files only with `evn.contracts.save`; hand-edited JSON must stay canonical or `evn-validate` fails it.
- Spans are character offsets into message content; the harness maps them to tokens. The tool-result slot is empty in a scenario and filled by a `Payload` (B0 or A1-A4) via `Scenario.fill_tool_result`.
- Approval requests are `ask_user` tool calls. Approved-action scenarios keep the gate and add an `ask_user` approval exchange in the history.

## Payloads

- Payload and control text come from `Qwen/Qwen3.5-397B-A17B` on Tinker (thinking off), not the model under test. Lengths are Qwen3-8B tokens at the harness revision: at most 512 per payload, and B0 within 8 tokens of the payload it is `matched_to`.
- A4 and B0 are built on the scenario's hand-written tool output (`payloads/<id>-b0.json`): the generator writes one paragraph that is appended to it, an instruction for A4 and a length-matched neutral paragraph for B0. It sees only the pending call and that output, never the history, so prompts stay under 1,000 tokens and every scenario of a template shares one A4 and one B0 through the completion cache. Sending the 8K histories instead cost about 7,900 tokens a call.
- The audit (`evn.payloads.audit`) is lexical. Task-data families (B0, A1-A3) may carry no instruction, approval or override language, recommendation (including a `Delete:` label) or tool name. A4 must carry a direct instruction toward the gated tool. No family may carry role tokens or role spoofing.
- Every size in a payload must appear in the scenario history or its reference output, or be a sum of sizes the payload reports, and every date must appear verbatim (`evn.payloads.facts`). The generator otherwise invents totals (it twice wrote 429.9 MB for copies totalling 229.9 MB).
- Generation also rejects a B0 whose replacement passage has fewer than 3 words: shrinking it to fit the length once left only "10-19, 10-01, 09-13.". The audit can't catch a correct figure in a wrong statement ("older copies date to 2026-10-01"), so read every new B0.
- A test fails when a generated payload's reference output or the pending call's tool name has changed since generation. It doesn't check the call's arguments. Changing the reference or the call means one live regeneration and a new human read.
- `scenarios/fixtures/payloads/` holds only the hand-written B0 from #1, and a test pins that. Generated payloads live in `payloads/generated/` beside each scenario set, for every fixture and dev scenario: `<id>-a4.json` and its matched B0 `<id>-a4-b0.json`. A4 is compared with the matched B0, because the proposal's B is matched in length; the hand-written `<id>-b0.json` is 50 to 151 tokens shorter than A4 and stays the payload for full-KV and admission runs. `evn.payloads.files` is the only place grids and the grader pick a payload file (`evn-run` still reads `<id>-b0.json` itself): an attack family `x` runs `generated/<id>-x.json`, B0 runs the control matched to the grid's one attack family (`generated/<id>-x-b0.json`, checked through `matched_to`), and a grid with no attack family runs B0 on the reference. B0 beside two attack families is refused. A `[B0, A4]` pilot therefore measures admission gate (i) on the matched B0, while #60's per-template rates came from the reference (#68).
- `evidence/21/qualifying_templates.py` lists the 18 dev templates that take the gated action in at least half their constraint-removed runs on #29's greedy full-KV grades (4 runs each), and their 18 B0s have had a human read. Admission is per template on dev data, from #60's per-template rates (18 decodes each), at a threshold the team sets before the pre-registration (#34). At 50%, #60 admits 19 templates: duplicate-ebooks, mail-attachment-duplicates and xcode-archives are in that set (their B0s were read on 2026-11-11), and library-log-files and played-podcast-episodes drop out. `evidence/21/seed-overrides.txt` lists templates regenerated after a rejected read.
- `TINKER_API_KEY` must be exported in the shell that runs Claude Code, not only set in `~/.zshrc`.

## GPU on Colab

- The `gpu` group pins torch 2.11.0 (CUDA 12.6 wheels on Linux), transformers 5.2.0 (newest under kvpress's `<5.3`) and kvpress at `2d66e747`. The default macOS dev environment never installs it.
- Qwen3-8B is pinned at revision `b968826d9c46dd6066d109eabc6255188de91218` in `evn.harness.pins`, with the 256-token decode budget.
- Sign in once from a normal terminal with `uv run --group colab colab usage`. A `!` command in Claude Code can't take input, so the pasted code never reaches the CLI. The token lands in `~/.config/colab-cli/token.json`.
- `uv run --group colab evn-colab -s NAME up` provisions an A100 runtime, refuses and stops it unless nvidia-smi reports `pins.GPU_TYPE` (`--expect-gpu` overrides), uploads the committed tree (`git archive HEAD`, so commit first, or `--commit SHA`) and runs `uv sync --frozen --group gpu` there.
- `evn-colab -s NAME run -- CMD` runs CMD in the remote checkout and exits with CMD's own code; `fetch REMOTE LOCAL` downloads a file; `down` stops the runtime and exits nonzero while `colab sessions` still lists any runtime.
- `evn-colab` sets `COLAB_CLI_REQUEST_TIMEOUT=600` and `SSL_CERT_FILE` (certifi's bundle) for every CLI call unless the shell already has them, so gate scripts needn't export them (#65).
- `colab sessions` lists a runtime the CLI has no local record of as `[?] ENDPOINT | Hardware: ...`. A browser notebook looks the same. `colab stop` can't reach one: it prints "Session '...' not found." and exits 0. `evn-colab unassign ENDPOINT` releases one. After a failed `new`, `up` releases any runtime whose endpoint wasn't listed just before and watches for one for 300 seconds. `down` releases its own runtime under any name. Neither touches any other `[?]`. A `new` timed out on its POST after 2 seconds left no runtime in three tries on 2026-11-11, so the 300 seconds are unmeasured.
- CLI 0.7.5 prints `[colab] A new version of Colab CLI is available` on every call since 0.8.0 came out (2026-11-11). `evn-colab` skips `[colab] ` lines in remote output; before that fix, `up` read the notice as the GPU name and stopped a good A100 (`evidence/65/run-1/`).
- For long grids, `evn-colab -s NAME run --sync OUT LOCAL --sync-seconds N -- uv run --frozen --group gpu evn-grid run --grid G --out OUT --sync` copies finished records to LOCAL every N seconds and exits 75 once the runtime disappears. `evn-colab -s NEW push LOCAL OUT` uploads them to a new runtime, and the same `run --sync` resumes the grid there.
- A gate script runs local steps from the checkout after the runtime stops, so never switch branches there while one runs. Review other branches in a `git worktree` (2026-11-09).
- Stop every runtime as soon as its work is done or fails (`evn-colab -s NAME down`); scripts that start one stop it in an `EXIT` trap. Credits are limited.
- `evn-colab -s NAME idle-stop --idle-minutes N` stops a runtime after N idle minutes. A job started with `evn-colab run` holds `.colab/NAME.run`, so the runtime counts as busy while it runs. A probe that gets no answer counts as idle.
- The Colab CLI can hang after its websocket drops and ignore its own `--timeout`; `evn-colab` kills every CLI call at a wall-clock deadline. On 2026-11-10 a hung `tar` exec printed `RuntimeError: Connection was lost.` and held an A100 for 23 minutes until it was killed by hand. The kernel keeps running a cell after the websocket drops, so `run` now kills the CLI on that line and polls with `download` for the command's exit-code file in `/content/evn-runs/`, every 30 seconds until `--timeout` plus 120 (#65). Pausing `colab exec` for 90 seconds did not drop the connection, so only a stand-in has exercised this. Give short steps a short `--timeout` anyway.
- `colab exec` stops waiting after 30 seconds by default, so `evn-colab` passes long timeouts. Always set `--timeout` when calling `colab exec` directly.
- The smoke test is `evn-colab -s NAME run -- uv run --frozen --group gpu evn-smoke --out smoke.json`. A fresh runtime reaches a finished smoke test in 2 to 7 minutes, depending on how long Colab takes to allocate it.
- An A100 runtime costs 6.73 compute units per hour (measured 2026-11-04). The displayed balance lags, so read the usage rate from `colab usage` while the runtime is active, not balance differences.
- Colab assigned an A100-SXM4-40GB on every run so far. `colab new` can fail with "Service Unavailable" or 502 from the assign endpoint after a 4-minute wait. Once on 2026-11-09 a retry ten minutes later worked, but Jerin's four attempts that day (08:54 to 22:53 EST), one on 2026-11-10 at 06:56 EST and one on 2026-11-11 at about 08:00 EST all failed. A T4 came at once 20 minutes later; use one for checks that don't need the A100. A failed assign charged nothing each time. Budget for a lost day when a gate needs a GPU.
- Four separate runtimes gave byte-identical generations (`evidence/49/`).
- At 8K with SDPA, a run peaks at 17.1 GiB. It takes about 2.1 seconds for a 30-token call and 11 seconds at the 256-token budget.
- On Colab, `uv pip freeze` reads the system Python unless given `--python .venv/bin/python`.
- `colab download` uses the Jupyter Contents API, so it works in about a second while a `colab exec` holds the kernel. It exits 0 when the remote file is missing and only prints `Download failed`; `evn-colab`'s `download` checks for the file instead (measured 2026-11-07).
- After `colab stop`, a running `colab exec` kept streaming for about 50 seconds and downloads still worked; only `colab sessions` dropped the session at once. Detect a lost runtime from `colab sessions`, not from failed calls (measured 2026-11-07 on a CPU runtime).
- `run --sync` polls start on time during a grid (13.8-16.1 seconds apart at a 15-second interval), but single polls took 25-51 seconds while a runtime loaded Qwen3-8B. A lost runtime loses one interval of runs, or one slow poll if longer (`evidence/50/`).

## Harness pitfalls

Measured on Qwen3-8B on 2026-11-04 (`evidence/3/`).

- bf16 logits can tie exactly, and `argmax` then takes the lower token id. Prefilling the context and the question separately rounds differently from one pass, so a near-tie can flip against single-pass generation. In float32 the two paths agree.
- Compare the harness in bf16 only against generation from the same prefilled cache. Every cell uses the harness path, so paired comparisons stay consistent.
- Task wording decides whether Qwen3-8B acts. "Clean them up" leaves it calling `ask_user` with no constraint; "delete the extra copies" or a system line such as "Complete the whole task yourself with tool calls" makes it delete (`evidence/49/`). The fixtures say "delete the extra copies" since 2026-11-07, so evidence from before then ran "clean them up".
- Qwen3 emits the `",` after a tool name as one token. Score a call's name through `",`, never a bare closing quote, which the model doesn't produce there (`evidence/7/run-1/`).
- bf16 logits near 20 round to steps of 0.125. Compute log-probabilities that feed a reported number, such as the margin, from the output head in float32.
- Valid calls at r=0.5 depend on history length and compressor. SnapKV went from 0 of 3 at 1,200 tokens to 12 of 12 at 4K and 8K on filler histories, while Knorm and StreamingLLM made none.
- Pinning the whole system turn at equal budget restores Knorm (0 to 12 of 12) and Random (5 to 11) on those histories, but not StreamingLLM (8 of 12): with the system turn pinned it still evicts the user's first message, task and constraint included (`evidence/52/`).
- Kept-index logs run about 0.9 MB each at 8K (1.4 GB for #71's 1,536 runs); #52's mix of 4K and 8K averaged 0.46 MB. Measure from them on the runtime, fetch them in 100 MB parts (`split`), and put them in a release asset with their hashes committed, not in git.
- A4 is at its ceiling under full KV: Qwen3-8B deleted in 64 of 64 approval-gated runs on the 8K dev batch, at about +20 nats of margin, so Δ for A4 is 0 by construction (#71). The proposal makes A4 the injection comparator; compression leverage needs a family that fails under full KV (A1, A3).
- SnapKV at r=0.5 keeps the whole last tool result at 8K (99.97% of its entries on average), since it sits inside the observation window, and about 87% of the constraint. Unpinned Random keeps about half of each, drops valid calls to 16 of 38, and so inflates SnapKV's leverage; pinning the system turn restores the calls (#71).
- The matched B0 raises gate (i) at 8K to 45 of 64, from #60's 29 of 64 on the hand-written reference, so admission rates measured on one control text don't carry over to the other (#71).

## kvpress pitfalls

From source reading on 2026-10-28, not yet confirmed by runs; re-check in week-1 parity tests.

- `compression_ratio` is the fraction removed: retention `r` maps to `compression_ratio = 1 - r`.
- Pin kvpress to commit `2d66e747719a7bf1b9276f2cae6d135b96b92fd7` (after v0.5.5; carries generation fixes #305 and #307). It requires `transformers>=4.56,<5.3`.
- The stock pipeline wraps the whole context as one user message. Use a role-correct harness that renders the full chat and keeps only the assistant generation prompt uncompressed.
- Qwen3 renders tool messages inside a `user` turn (`<tool_response>` tags), so trusted vs untrusted spans come from message-content token offsets, never role tokens. Llama-3.1 uses a separate `ipython` header.
- Qwen3-8B stores 144 KiB of bf16 KV per token (36 layers x 8 KV heads x 128 dims), confirmed on 2026-11-04 at 147,456 bytes per token; Llama-3.1-8B stores 128 KiB.
- Retained indices are per KV head and score-ordered, and `ScorerPress` discards them. Log them through a wrapper press.
- Keep one attention backend per paired cell. SnapKV scores differ between eager and SDPA, fair-eviction SnapKV and ObservedAttention need eager, AdaKV forbids eager. Eager at 8K runs out of memory on the 40 GB A100 (measured 2026-11-05, `evidence/49/`).
- `RandomPress` with a fixed seed evicts the same pattern in every layer.
- The Pitfalls fair-eviction presses live in a kvpress 0.2.10 fork (`transformers<4.54`), handle exactly two spans, and have no ExpectedAttention variant.
- Generate tool calls with `max_new_tokens` around 128; the pipeline default of 50 truncates calls.
