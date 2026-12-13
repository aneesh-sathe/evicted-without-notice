# Environment for the issue #1 gate run

- **Repo commit:** `dc36775f02ee3fe367b74554006bcb17b1f932ba` on branch `issue-1-shared-contracts`. The run used a fresh `git clone` checked out at that commit, with no local changes.
- **Machine:** macOS 26.6.2 (build 25G83), arm64.
- **Tooling:** uv 0.12.15, Python 3.12.12. `uv sync --frozen` installed the packages from `uv.lock`.
- **Packages:** pydantic 2.14.1, pydantic-core 2.50.1, typing-extensions 4.16.0, typing-inspection 0.4.4, annotated-types 0.8.0, pytest 9.2.0, ruff 0.17.3, mypy 2.4.0.
- **GPU, driver, attention backend, model revision:** not applicable. This ticket defines data contracts and fixtures and runs no model, so it needs no GPU and no stand-in.
