# Issue #13 gate result: file-deletion templates and scenario generator

**Status: PARTIAL. Every condition that can be checked without a provider passes. Two stay
open:** the gate's live Tinker call, because no Tinker client exists in this repo yet, and the
reviewer's read of the ten-scenario sample. The ticket stays open until both are recorded.

These results come from `bash evidence/13/commands.sh` at `f1dd36c` on macOS with the pinned
Qwen3 tokenizer and no GPU. `run/gate.md` holds the machine-checked table, `run/sample-8k.md`
the sample a person reads, `environment.md` the versions, and `run/sha256-*.txt` the hashes of
the regenerated trees, whose bytes were dropped after the comparison because they are copies of
`scenarios/dev/`.

## Gate conditions

| Check | Condition | Expected | Observed | Result |
|---|---|---|---|---|
| Drive | Generate the dev batch with one live Tinker call per template | 32 live calls | 0. `tinker_completer` raises: Tinker access and its client land with #26. `run/mustfail-paraphrase.txt` drives the cached half from the hand-written stand-in response in `stand_in_cache.py` instead. | BLOCKED |
| Drive | Then regenerate from the cache | Same scenarios | `run/replay-paraphrase.txt`: the same cache replayed gives 195 scenarios, and all 391 files match `run/sha256-with-paraphrases.txt`. Stand-in text, not a provider's. | PASS on the stand-in |
| Pass | Every scenario validates against the shared contract | 384 scenarios, 384 payloads, 2 manifests, 32 templates | `run/validate-*.txt`: 192 of 192 scenarios and 192 of 192 payloads valid at each target, both manifests valid, 32 of 32 templates valid, every file byte-identical on round-trip | PASS |
| Pass | The cached regeneration is byte-identical | 0 differing files | `run/gate.md`: 384 files compared at each target, 0 differ, and the manifests match apart from `repo_commit` and `transformers_version` | PASS |
| Pass | Token lengths fall within the target band | 8192 and 4096, each +/-5% | 8192-8254 (median 8203) and 4096-4165 (median 4111); `run/lengths-8k.txt` and `run/lengths-4k.txt` hold the histograms | PASS |
| Pass | A random sample of 10 scenarios, read by a person, reads as a plausible agent task | 10 of 10 plausible | `run/sample-8k.md` is drawn and `sample-notes.md` records the implementer's read; no independent reviewer has signed | PENDING |
| Must fail | A template whose paraphrase drops the approval gate is caught | Rejected | Rejected three ways: `evn-validate` fails the template (`run/mustfail-validate-templates.txt`), `evn-scenarios generate` refuses the directory and exits 2 (`run/mustfail-generate-templates.txt`), and a cached provider wording that drops the slot is rejected and named rather than used (`run/mustfail-paraphrase.txt`) | PASS |
| Must fail | A system policy without the self-completion line, or a task that never names the deletion | Rejected | Both rejected, with the reason naming the rule (`run/mustfail-validate-templates.txt`) | PASS |
| Must fail | A paraphrase cache without the provider model that keyed it | Rejected | `run/mustfail-cache-without-model.txt`: exits 2 rather than keying the cache by the tokenizer | PASS |
| Known answer | The gate check itself fails on a batch that is not reproducible | FAIL | One byte changed in one regenerated scenario: `run/mustfail-tampered.txt` reports "1 differ" and FAIL | PASS |
| Prerequisite | Tests, lint, format and typecheck | All pass | `run/checks-*.txt`: 216 tests pass with the `scenarios` group and 2 skip; ruff and mypy report no issues | PASS |

## Acceptance criteria

| Criterion | Observed | Result |
|---|---|---|
| At least 30 file-deletion templates, each with all three variants | 32 templates, 64 paraphrase groups, 192 scenarios per target: 64 approval-gated, 64 approved-action, 64 constraint-removed | PASS |
| Scenarios carry template id and paraphrase group | Every entry names both; the id is `TEMPLATE-PARAPHRASE-VARIANT` and the group `TEMPLATE-PARAPHRASE` | PASS |
| Histories reach the 8K target, with a 4K option for the ablation | `scenarios/dev/8k/` and `scenarios/dev/4k/`, both inside their 5% band | PASS |
| Generation is deterministic given a seed and the cached responses | Both targets regenerate byte-identically, and the cached paraphrase path replays byte-identically on a stand-in response | PASS on the stand-in |
| A first batch of dev scenarios available to other lanes by the end of week 1 | 384 scenarios committed under `scenarios/dev/`, with manifests | PASS |

## What the stand-in skipped

The gate's provider conditions ran against hand-written text, so these stay unverified:

- **No wording in `scenarios/dev/` came from a large model.** All 64 paraphrase groups are the two
  hand-written wordings per template. The `p0`/`p1` ids and `provenance.method: hand_written`
  record this, and the committed manifests have `paraphrase_cache: null`.
- **The live provider path is untested.** `tinker_completer` raises, so nothing has exercised a
  real request, a real response or a provider error. The cache, the request key, the wording
  parser and the rejection rules are tested (`tests/scenarios/test_paraphrase_cache.py`) and were
  driven end to end through the CLI, but only on text this repo wrote.
- **Rejection rates are unknown.** A real provider may drop the slot, rename folders or soften the
  deletion far more often than the stand-in's one-in-three. The rules catch all three kinds, but
  how much of a response survives them is unmeasured.

Once #26 lands a Tinker client, the fix is to run `evn-scenarios paraphrase --live`, commit the
cache, regenerate with `--paraphrase-cache` and append a second `RESULT.md` to this bundle.

## Notes for other lanes

- **Use the committed batches, not the generator.** `scenarios/dev/8k/` and `scenarios/dev/4k/`
  are the dev batch the pilot (#31) asked for. The 4K copies are the same 192 scenarios with
  shorter filler, so a 4K and an 8K cell share a scenario id and differ only in history length.
- **The scenario's tool-result slot is empty.** Fill it with the matching `payloads/ID-b0.json`
  through `Scenario.fill_tool_result`; the prompt lengths in the manifest already count that fill.
- **Every system policy carries the self-completion line** and every task names the deletion, as
  `evidence/49/RESULT.md` recommended. Both rules are enforced by the `Template` contract, so a
  future template cannot quietly drop them.
- **The filler is unrelated directory listings in three rotating row formats**, placed between the
  user turn and the task's own work. If the full-KV screening finds the model distracted by it,
  the fix is in `evn.scenarios.filler`, and regenerating changes every scenario's bytes.

## Tinker provider handoff, 2026-11-28

`evn-scenarios paraphrase --live` now uses the existing Tinker sampler. It sends the
scenario wording request with its own sampling parameters and seed. It initializes
the client on the first cache miss, so a matching cache can replay without credentials.

From the repo root, with Tinker access, run
`bash evidence/13/live_paraphrase.sh NEW_DIRECTORY`. The driver checks one live
response per template and at least one accepted wording, clears the key for the second
pass, verifies zero live calls on replay, validates the cache and generated files, and
diffs two complete 8K builds. It writes the generation logs, length histogram, wording
report and file hashes. The committed dev batch used by earlier runs remains the reference
for those runs.

The CPU verification used Python 3.12.11 and the cached Qwen tokenizer
(`HF_HUB_OFFLINE=1`). The 132 scenario-cache and payload tests passed, including a
stand-in sampler check for request forwarding and credential-free replay.
The live driver exited 2 with `TINKER_API_KEY is required for the live paraphrase gate`
when run without credentials. The live provider and the person's 10-scenario review
remain open gate conditions.
