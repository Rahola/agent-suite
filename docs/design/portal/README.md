# Portal design (mockup)

Status: the skill catalog and agent view are generated in this visual language (`agent-factory skills portal`, `farm render`). Updated 21 Nov 2026.

The portal that runs today is the static page that `agent-factory registry portal` generates from the registry ([registry.py](../../../packages/agent-factory/src/agent_factory/registry.py), [idea](../../ideas/agent-portal.md)). This folder holds a design for what the portal should become first: a catalog for consumers, starting with agent skills and the evidence behind them. Agents and tools served over MCP follow in the same catalog.

## Direction

The portal is for consumers first. Skills come first because they need no runtime, no model costs and no answer to the identity question: a consumer finds a skill, sees how it did in the agent-suite tests and installs it in their own agent. The catalog then grows to the two consumer use cases that need a running service:

1. **Headless agents over MCP.** A deployed agent, model included, called as an MCP tool from the consumer's own agent.
2. **Deterministic tools.** Automations and scripts without a model, offered through the same catalog. They are tested like ordinary software, not with behaviour tests.

Building agents stays in the back office (spec, test suite, factory). Agent templates may come later.

### What "passed" means

A skill is shown as passed only when it has passed the agent-suite tests and the run has been recorded. A collection's own registry saying which agents a skill works with is not evidence. The card keeps two things apart:

| On the card | Means | Comes from |
|---|---|---|
| **agent-suite tests** | Passed, failed or not tested yet; for a run: the test domains, the model, the skill version and the date | A recorded agent-suite run on the skill |
| **Installs into** | The agents an installer exists for | The collection's adapters |

The test suite tests a skill on models (`profile:model`), not on a particular coding agent, so the evidence names the model. Until skill testing exists, every skill shows "Not tested yet". The canvas has an `evidence` tweak that previews the passed state with placeholders.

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
| Hero | Purpose, the path from `SKILL.md` through the test suite (triggering, tasks on models, injection and spoof) to a recorded result, counts of skills, collections and install targets | The two skill registries |
| Catalog | Type switch (skills now; agents and tools later), filter by collection, a card per skill: id, collection, category, version, description, dependencies, the agent-suite test result, the agents it installs into | [skills/registry.yaml](../../../skills/registry.yaml) and [edgy-skills `registry.yaml`](https://github.com/Rahola/edgy-skills/blob/main/registry.yaml) |
| How a skill earns its place | Described, checked in the collection's CI, passed agent-suite tests, versioned | [Planned use case](../../use-cases.md#testing-the-quality-of-a-skill-collection), edgy-skills `VALIDATING.md` and `CHANGELOG.md` |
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

## Built and still open

- **Built: skill catalog.** `agent-factory skills portal` reads the collections' `registry.yaml` files and the recorded results, and a farm with a `skills:` section writes it as the front page (`portal/index.html`, the agent view moves to `portal/agents.html`). Search and the collection filter are a small inline script; without it every skill is listed.
- **Built: minimum skill testing.** `agent-suite skill-test` runs triggering and task cases on a model and writes one result file per skill (skill id and version, `SKILL.md` hash, collection commit, model, domains and their results, date). A skill is shown as passed only from a complete, passing result for the version and the exact `SKILL.md` it now has.
- **Open: injection and spoof for skills.** The card shows the domains that were run; these two are not run yet. The mockup's "Injection, spoof" chip is therefore not shown.
- **Open: dark mode.** The generated pages are light only, like the design (`color-scheme: light`).
- **Open: fonts.** The pages use Space Grotesk, Inter and JetBrains Mono when installed and fall back to system fonts; nothing is loaded from a third-party host behind the sign-in.
- **Open: agents and tools over MCP** need a way to expose an agent as an MCP server, access requests and the caller's identity ([idea](../../ideas/agent-portal.md), open questions 1 and 2).
