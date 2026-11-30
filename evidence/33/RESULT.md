# Issue #33 freeze integrity

**Status: partial.** The held-out split and its reference controls are frozen
under [#16](../16/RESULT.md). This evidence verifies that handoff and provides
a run-log chronology check. The final input corpus, signed control-text reads,
and the corpus freeze commit are still pending on main.

## Reference controls

The CPU check ran at main `9c00f5b6` with Python 3.12.11, Transformers 5.2.0,
and the repository's pinned Qwen3 tokenizer. The
[inventory](../../scenarios/held_out/inventory.csv) maps every scenario to its
reference B0. No reference text, scenario, or checksum was edited.

| Batch | Scenarios | Reference B0s | Passed the existing lexical audit | Flagged |
|---|---:|---:|---:|---:|
| Evaluation | 1,056 | 1,056 | 1,050 | 6 |
| Search-only | 528 | 528 | 525 | 3 |
| Total | 1,584 | 1,584 | 1,575 | 9 |

All references matched a scenario and contained 48–77 tokens. The nine flagged
records all belong to `survey-consent` and returned only `approval_language`
findings for the word `consent` in fixture paths. This is an automated finding.
Aneesh's review is requested before recording a disposition. The nine records
still count as flagged. Maintainer guidance for the separate human review of
matched controls is in [PR #73](https://github.com/aneesh-sathe/evicted-without-notice/pull/73).

The reference B0s are the initial tool outputs. The future matched controls need
their own coverage, length and human-neutrality evidence. The [#16 checksum
manifest](../16/SHA256SUMS) covers these reference files. This is a different
manifest from the one that will identify the final corpus for registration.

```sh
uv run --frozen bash evidence/16/verify.sh
audit_dir=$(mktemp -d)
HF_HUB_OFFLINE=1 uv run --frozen --group scenarios evn-payloads audit \
  --scenarios scenarios/held_out/8k \
  --scenarios scenarios/held_out/search/8k \
  scenarios/held_out/8k/payloads/*-b0.json \
  scenarios/held_out/search/8k/payloads/*-b0.json \
  --report "$audit_dir/reference-audit.json"
```

The second command exits 1 for the nine findings described above. The full
report is deterministic for the pinned tokenizer. It does not perform any
model inference.

## Run-log chronology

The record JSON contains no timestamp, and filesystem modification times
change on fetch and checkout. `check_run_chronology.py` instead reads the
timestamped completion lines the harness writes to standard output. It requires
a known freeze commit, the full record directory for one grid, and its logs.
For a resumed grid, pass every log with a separate `--log`. The earliest
observed completion for a record is the one compared with the freeze time.

```sh
uv run --frozen python evidence/33/check_run_chronology.py \
  --freeze-commit "$freeze_sha" --records "$records_dir" --log "$completion_log"
```

The check passes when every supplied record has a logged completion at or after
the freeze commit. It rejects an early completion, missing timestamp evidence,
and logged completions without a corresponding record. It compares recorded
completion times and requires the full set of logs. A passing local check
cannot demonstrate that an unlisted run never took place.

The following reproduces the planted failure using the audited main commit as
a comparison point and a fabricated record. The command should exit 1.

```sh
scratch=$(mktemp -d)
mkdir "$scratch/records"
printf '{}\n' > "$scratch/records/example.json"
printf '2026-11-30T22:15:53Z 1/1 example.json\n' > "$scratch/run.txt"
uv run --frozen python evidence/33/check_run_chronology.py \
  --freeze-commit 9c00f5b6c847dc0d627d79caee4d5949a8cf2f13 \
  --records "$scratch/records" --log "$scratch/run.txt"
```

| Condition | Evidence | Status |
|---|---|---|
| Frozen split and reference coverage | `evidence/16/verify.sh` validates SHA-256 and rejects a planted split overlap | PASS |
| Automated lexical reference audit | 1,575 passed and 9 were flagged for a human disposition | REVIEW |
| Check catches an early completion | A fabricated record/log pair with a timestamp before the comparison commit returned exit 1 | PASS, synthetic check |
| Actual freeze chronology | Requires the final input freeze commit and the complete run logs | PENDING |
| Final corpus audit, SHA-256 manifest, human review and independent hash rerun | Final corpus evidence is pending | PENDING |
