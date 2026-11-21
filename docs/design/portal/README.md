# Portal design (mockup)

Status: visual direction for the portal. Not yet applied to the generated page. Updated 21 Nov 2026.

The portal that runs today is the static page that `agent-factory registry portal` generates from the registry ([registry.py](../../../packages/agent-factory/src/agent_factory/registry.py), [idea](../../ideas/agent-portal.md)). This folder holds a design for what the portal should become first: a catalog for consumers, starting with agent skills and the evidence behind them. Agents and tools served over MCP follow in the same catalog.

## Direction

The portal is for consumers first. Skills come first because they need no runtime, no model costs and no answer to the identity question: a consumer finds a skill, sees how it was checked and installs it in their own agent. The catalog then grows to the two consumer use cases that need a running service:

1. **Headless agents over MCP.** A deployed agent, model included, called as an MCP tool from the consumer's own agent.
2. **Deterministic tools.** Automations and scripts without a model, offered through the same catalog. They are tested like ordinary software, not with behaviour tests.

Building agents stays in the back office (spec, test suite, factory). Agent templates may come later.

## Files

| File | What it is |
|---|---|
| [Main.dc.html](Main.dc.html) | The front page as a Claude Design artboard (`.dc.html`). The markup and inline styles are plain HTML; the `{{…}}` holes and the script at the end are the design tool's template format, so the file does not render on its own in a browser. |
| [canvas.json](canvas.json) | The design canvas index: one fluid page artboard, 1440 px wide. |

The live, editable version is the Claude Design canvas "Agent-suite portal". These files are a snapshot of it; when the design changes, export it here again in the same change.

## What the page contains

| Section | Content | Source |
|---|---|---|
| Header | Catalog, how we verify, install, roadmap, search, link to the source | — |
| Hero | Purpose, the path from `SKILL.md` through checks to the agents a skill was run with, counts of skills, collections and agents | The two skill registries |
| Catalog | Type switch (skills now; agents and tools later), filter by collection, a card per skill: id, collection, category, version, description, dependencies, the agents it was checked with | [skills/registry.yaml](../../../skills/registry.yaml) and [edgy-skills `registry.yaml`](https://github.com/Rahola/edgy-skills/blob/main/registry.yaml) |
| How a skill earns its place | Described, checked, run with agents, versioned | [AGENTS.md](../../../AGENTS.md), edgy-skills `VALIDATING.md` and `CHANGELOG.md` |
| Install | Install commands for both collections, links to the collections | `tools/skills.py`, edgy-skills `adapters/` |
| Roadmap | Headless agents over MCP, deterministic tools, governance evidence per agent | [Idea: agent portal](../../ideas/agent-portal.md) |

The catalog shows the real skills of both collections as of 21 Nov 2026 (six EDGY skills, two Agent-suite skills). The descriptions are shortened from the registries.

## Visual language

| Token | Value | Use |
|---|---|---|
| Forest | `#0E3B2A` | Dark panels, logo, active filter, install button |
| Ink | `#0E2A20` | Body text, code blocks, footer |
| Accent | `#1A7A50` | Primary button, links (5.3:1 on white) |
| Mint | `#7FD8A8` | Accents on dark panels only |
| Mint tint | `#E3F2E9` | Icon tiles, version and agent chips, side panel |
| Ground | `#F4F8F5` | Page background |
| Line | `#DCE7E0` | Card borders |
| Muted text | `#3A4F45`, `#5A7266` | Secondary text |

Type: Space Grotesk for headings, Inter for body text, JetBrains Mono for skill ids, versions and commands. Icons are inline stroke SVG. Touch targets are at least 44 px, and the layout stacks at phone width.

## Gaps before this can be built

- **No skill catalog in the registry.** The registry lists deployed agents (`agent-factory registry`). The skills live in two `registry.yaml` files in two repositories. The portal needs a step that reads both, or a combined catalog.
- **"Checked with" is a claim, not a recorded run.** Both registries list the agents a skill has been run with, but no result file records when and with which version. Showing evidence per skill (date, version, result) needs the skill quality testing in the [planned use cases](../../use-cases.md#planned-use-cases).
- **The generated page has no script.** Filtering and search need JavaScript; the current page is static and served read-only by Caddy.
- **Dark mode.** The generated page follows `prefers-color-scheme`; the design is light only.
- **Agents and tools over MCP** need a way to expose an agent as an MCP server, access requests and the caller's identity ([idea](../../ideas/agent-portal.md), open questions 1 and 2).
