# Held-out split and hashes (#16)

**Candidate verified. The final freeze is pending human authoring.** The 8K candidate uses the recommended size from [#32](../32/RESULT.md). Its 176 new file-deletion templates each contribute two evaluation groups and one reserved search group.

| Batch | Templates | Groups | Scenario files | Pinned tokenizer length with reference B0 |
|---|---:|---:|---:|---:|
| `scenarios/held_out/8k` | 176 | 352 | 1,056 | 8,192–8,241 |
| `scenarios/held_out/search/8k` | 176 | 176 | 528 | 8,192–8,251 |

Each group has three variants. The evaluation batch includes 352 scenarios per variant. Every confirmatory grid points at the evaluation directory, and its manifest resolves 1,056 scenario paths with zero search members. The search files live in a sibling directory. The [inventory](../../scenarios/held_out/inventory.csv) lists the role, group, variant, scenario and B0 path for every row. Paths in the CSV are relative to the held-out directory.

## Verification

| Condition | Observed | Result |
|---|---|---|
| Dev and held-out template IDs, group IDs, normalized task wordings and file entities are disjoint | Zero matches against both dev lengths, including the search-only batch | PASS |
| A planted held-out group fails the same split check | The copied three-variant group has valid dev records and matching byte hashes. The check found its template, group, task and 882 scoped entity matches and exited 1. | PASS |
| Freeze can be verified by SHA-256 | All 3,942 candidate hashes match in the workspace and in a fresh export of the proposed tree. The list covers both dev and both candidate batch manifests, enrolled scenarios and reference B0s, the task catalog and the inventory. | PASS for candidate |
| About 50 scenarios have human-written task wordings | Zero. The task catalog was written with Codex. The 17 selected authoring templates can supply 51 scenarios once a person writes their evaluation wordings. | OPEN |
| Independent cross-lane recheck | Repeat the command below on the final freeze commit and record the output. | OPEN |

The leakage check reads both dev batches and both held-out batches. It compares recorded template and group IDs, normalized constraint-removed tasks, and parsed filesystem paths and listing entries scoped to their directory. Common basenames in different directories represent distinct files. The check does not detect semantic paraphrases beyond normalized text. See [the recorded output](verification.txt) and [the hash list](SHA256SUMS).

The full test suite passed with 569 tests and four skips using `HF_HUB_OFFLINE=1` and the cached pinned tokenizer. Ruff and mypy passed.

## Reproduce the candidate

Run from the repo root. The candidate uses seed `160032`, the Qwen3-8B tokenizer at `b968826d9c46dd6066d109eabc6255188de91218`, Transformers 5.2.0, Python 3.12.11 and Pydantic 2.14.1. The build and verification ran on macOS arm64. No model inference was needed. The manifest reports the base repo commit `0b5081e20cc7371bec1991483546c3dd9dbe29d2` and the generator ran with the workspace changes for this issue.

```sh
uv run --frozen --group scenarios python evidence/16/split.py build \
  --templates 176 --wordings 2 --out /tmp/evn-candidate-rebuild
uv run --frozen python evidence/16/split.py check --held-out /tmp/evn-candidate-rebuild
uv run --frozen bash evidence/16/verify.sh
```

Rebuilding from a later commit changes the manifest's `repo_commit` field. Compare the two manifests' entries to check regenerated scenario and B0 bytes. Use `verify.sh` on the frozen files themselves to compare every digest, including the manifests.

The recorded clean export used `git checkout-index --all --prefix="$candidate/"` with a fresh temporary directory, then ran `PYTHON="$python_bin" bash evidence/16/verify.sh` from that directory with `python_bin` set to the original checkout's `.venv/bin/python`.

## Human slice and handoff

The [authoring templates](authoring/) select 17 different task contexts from across the catalog. A human author should write a new task for `p0` in each template, keep one literal `{constraint}` slot and the same requested action and file entities, and set that wording's provenance to `hand_written` with null model, prompt and seed. Use `build --author-overrides evidence/16/authoring` with a new output directory. Confirm that `check --held-out` reports 51 human-written evaluation scenarios. Put the regenerated batches and inventory at their canonical paths, run `uv run --frozen python evidence/16/split.py hashes` from the repo root, and commit the completed authoring inputs, batches, inventory and hashes together.

Atharva has the candidate counts and inventory layout. Aneesh has been asked to run the cross-lane check after the freeze. [Issue coordination](https://github.com/aneesh-sathe/evicted-without-notice/issues/16#issuecomment-7227959807)

Give Atharva the final commit and `scenarios/held_out/inventory.csv` for #33. The `search_only` rows identify one group per template and its approval-gated scenario. The `evaluation` rows identify the payload destinations for the held-out grids. Ask Aneesh from the Harness lane to run `uv run --frozen bash evidence/16/verify.sh` from a clean checkout of the final commit and record the check and hash output here.
