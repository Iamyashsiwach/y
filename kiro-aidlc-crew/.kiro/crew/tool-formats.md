# What each tool expects

Checked in December 2026. These formats change, so confirm in the tool's own docs before you call
something a bug.

| | Claude Code | Cursor | GitHub Copilot | Kiro |
|---|---|---|---|---|
| Always loaded | `CLAUDE.md` | `.cursor/rules/*.mdc` with `alwaysApply: true`, `AGENTS.md` | `.github/copilot-instructions.md`, `AGENTS.md`, `CLAUDE.md` | `.kiro/steering/*.md` with `inclusion: always` (the default) |
| Loaded for some files | | `globs` in the `.mdc` | `.github/instructions/*.instructions.md` with `applyTo` | `inclusion: fileMatch` |
| Agents | `.claude/agents/*.md` | `.cursor/agents/*.md` | `.github/agents/*.agent.md` or `.md` | `.kiro/agents/*.md` |
| Agent must have | `name`, `description` | `name`, `description` | `description` | `description` in practice |
| Agent is identified by | `name` | `name` | the **filename** | `name`, else the filename |
| Skills | `.claude/skills/<name>/SKILL.md` | `.cursor/skills/<name>/SKILL.md` | `.github/skills/<name>/SKILL.md` | `.kiro/skills/<name>/SKILL.md` |

Easy to get wrong:
- The opening `---` must be the first line of the file. A blank line or hidden BOM character before
  it can stop the file loading. Windows editors sometimes add a BOM.
- An unquoted `: ` inside a description breaks the YAML.
- Claude Code ignores fields it doesn't know without saying so, so a typo fails silently.
- Claude Code agent names can't contain a colon.
- Copilot agent prompts are limited to 30,000 characters. Copilot helpers don't get the repo's
  instruction files unless `include-custom-instructions: true` is set.
- Skill descriptions are limited to 1,024 characters. In Kiro the skill `name` must match its folder.
- Kiro custom agents don't load steering or skills unless `resources` lists them.
- Copilot can also pick up `CLAUDE.md` and `.claude/skills`, so installing for both tools may load
  the same thing twice.
- Personal Kiro files in `~/.kiro` also load while you test. When testing the framework *in Kiro*,
  remember this crew is visible there too.
