# ADR 0012: Skills that are agent-neutral, with their own registry and installer

Status: accepted. Replaces what ADR 0007 and ADR 0009 say about where the skills live (`.claude/skills/`).

## Context

The design-stage skills were in `.claude/skills/`, from which only Claude Code loads them. The runtime and the tests are independent of model and agent, but the design pipeline in practice only worked with Claude Code. Also, the skills' reference files (`references/`) do not travel to agents that receive only one file.

## Decision

1. **Skills live in `skills/<category>/<id>/`.** Each is one self-contained `SKILL.md`; the references are merged into the same file as appendices.
2. **The frontmatter describes the skill independently of any agent:** `name`, `version`, `description`, `category`, `tags`, `agents`, `requires_tools`.
3. **`skills/registry.yaml`** lists the skills. `agents` means the agents the skill has been **run and checked with**, not the agents it would work with in theory.
4. **Claude Code loads the skills in this repository through symlinks** `.claude/skills/<id>` → `skills/<category>/<id>`. Verified with a headless Claude Code run.
5. **Our own installer, `tools/skills.py`** (Python, no dependencies outside the repository): `install` to the targets `claude-code`, `generic` and `cursor`, `print` for pasting into any agent, `list` and `check`. Development files (`evals/`) are not installed.
6. **Installing for an untried agent requires `--unverified`.**
7. **The model is general, the implementation our own.** The structure follows the same idea as other agent-neutral skill collections, but this repository depends on none of them.

## Consequences

Good:

- The design pipeline can be run with any agent that can read instructions and run commands.
- One source of truth: a skill is in one file, and `check` plus a test keep the registry, the frontmatter and the links in sync.
- The registry says honestly what has been verified.

Bad:

- **Symlinks do not work on Windows by default.** On Windows, Git creates a text file in place of a symlink, and Claude Code does not see the skills in this repository. Workaround: `python tools/skills.py install --all --agent claude-code`, or turn on Git's `core.symlinks`.
- **One long file per skill.** The appendices make `SKILL.md` grow (about 200–280 lines), and the agent reads everything at once.
- **The Cursor target is untried.** The rule format follows Cursor's documented `.mdc` format, but it has not been run with Cursor.
- **An installed copy can go stale** relative to the repository and its tools. The `version` field tells which version is installed.

## Alternatives considered

- **Skills stay in `.claude/skills/` and `AGENTS.md` points other agents there.** Rejected: the location signals a tool for one agent, and the reference files do not travel.
- **Copies kept in sync by a test.** Rejected: the same content in two places.
- **Using another repository's installers.** Rejected: this repository must not depend on another skill collection.
