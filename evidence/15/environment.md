# Environment for the issue #15 gate run

- **Repo commit.** `run/commit.txt`, on branch `issue-15-constraint-placement`.
- **No GPU and no model, and none is needed.** This ticket writes scenarios and compares them.
  The only model artefact involved is the **tokenizer**, which counts prompt tokens so each
  scenario's filler history reaches the 8K target; nothing generates text and nothing is run
  through Qwen3-8B. Whether the model behaves differently when the constraint moves is #37's
  question, and this gate says nothing about it.
- **Tokenizer.** `Qwen/Qwen3-8B` at revision `b968826d9c46dd6066d109eabc6255188de91218`
  (`evn.harness.pins`), through transformers 5.2.0 from the `scenarios` group, which installs the
  tokenizer alone and no torch (`run/versions.txt`). That is the same tokenizer and the same
  version the committed dev batch was fitted with, which is what makes the known-answer check
  exact rather than approximate.
- **Local machine.** macOS 26.5 on arm64 (Apple silicon), uv 0.11.19, Python 3.12.11.
- **Determinism.** The filler history comes from a seeded generator keyed by the base seed and the
  scenario id, so the set is fixed by `--seed 0` and the pinned tokenizer. `run/determinism.md` is
  a full regeneration compared file by file against the committed set, and `run/sha256-set.txt`
  holds the hash of every one of the 360 files for an independent re-run.
- **What the stand-ins are.** None. Every command in `commands.sh` is the committed CLI, run on the
  committed templates and the committed set; the tamperings in `run/tampered.md` are copies of that
  set with one field changed, which is the only synthetic input here.
