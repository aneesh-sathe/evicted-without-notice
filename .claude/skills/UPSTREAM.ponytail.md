# Vendored: ponytail

`ponytail/`, `ponytail-review/`, `ponytail-audit/` and `ponytail-debt/` are
byte-for-byte copies of the `skills/` directory of
[DietrichGebert/ponytail](https://github.com/DietrichGebert/ponytail) at commit
`96608e078b2d5ea607c5c3b8b5a54d1c1fba6846` (2026-10-29, plugin 5.3.3). MIT
licensed; the notice is `LICENSE.ponytail`.

Vendored rather than installed as a plugin
(`/plugin marketplace add DietrichGebert/ponytail`) so every lane gets the same
rules with no per-machine setup, and so the text a review is run against is
pinned in git next to the evidence it produced.

`.agents/rules/ponytail.md` is the same prompt in the form read by agents that
load a rules file instead of skills (Cursor, Copilot, Codex, Gemini), copied
unchanged from upstream.

Not vendored: upstream's Node hooks (`hooks/`), the status band, and the
`ponytail-gain`/`ponytail-help` skills. The hooks auto-activate the mode and
write a per-turn cost, token and task-name row to `~/.config/ponytail/band/`,
optionally POSTing it to a webhook. This repo holds unpublished attack payloads
and scenario text, so nothing per-turn leaves the machine; the `## Agents`
section of `CLAUDE.md` activates the mode instead.

## Updating

```bash
B=https://raw.githubusercontent.com/DietrichGebert/ponytail/main
for s in ponytail ponytail-review ponytail-audit ponytail-debt; do
  curl -sS -o ".claude/skills/$s/SKILL.md" "$B/skills/$s/SKILL.md"
done
curl -sS -o .agents/rules/ponytail.md "$B/.agents/rules/ponytail.md"
```

Then bump the commit above and read the diff: these files are the review
standard, so an upstream change changes how PRs here are judged. It is not a
dependency bump.
