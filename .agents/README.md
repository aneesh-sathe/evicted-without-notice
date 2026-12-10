# .agents

Rules for coding agents that read a rules file rather than Claude Code skills
(Cursor, Copilot, Codex, Gemini, OpenCode). `rules/ponytail.md` is the lazy
senior dev prompt; `.claude/skills/UPSTREAM.ponytail.md` says where it comes
from and how to update it.

Claude Code reads `.claude/skills/` and `CLAUDE.md` instead and does not need
this directory.
