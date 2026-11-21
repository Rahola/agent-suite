# Portal design (mockup)

Status: visual direction for the agent portal. Not yet applied to the generated page. Recorded 21 Nov 2026.

The portal that runs today is the static page that `agent-factory registry portal` generates from the registry ([registry.py](../../../packages/agent-factory/src/agent_factory/registry.py), [idea](../../ideas/agent-portal.md)). This folder holds a design for how that portal could look and what it could grow into: a front page for the whole agent life cycle, not only the list of running agents.

The copy in the mockup is in Finnish, like some of the examples under `examples/`. The agents, owners and approval items in it are illustrative; counts are `[N]` placeholders.

## Files

| File | What it is |
|---|---|
| [Main.dc.html](Main.dc.html) | The front page as a Claude Design artboard (`.dc.html`). The markup and inline styles are plain HTML; the `{{…}}` holes and the script at the end are the design tool's template format, so the file does not render on its own in a browser. |
| [canvas.json](canvas.json) | The design canvas index: one fluid page artboard, 1440 px wide. |

The live, editable version is the Claude Design canvas "Agent-suite portaali". These files are a snapshot of it; when the design changes, export it here again in the same change.

## What the page contains

| Section | Content | Source in this repository |
|---|---|---|
| Header | Navigation (overview, catalog, governance, testing, releases), search, notifications, user | — |
| Hero | Purpose of the suite, "new agent" and "browse catalog" actions, an agent network illustration (orchestrator and specialised agents) and three counters | Counters: registry entries by state |
| Agent life cycle | Five steps: definition, governance, build, testing, release | [Architecture: life cycle](../../architecture.md#life-cycle-from-a-need-to-a-running-agent) |
| Agent catalog | Cards with owner, state, description, life-cycle progress and tags; filter by state | Registry entry and the agent card (`card.owner`, `card.description`, `status.state`) |
| Awaiting approval | Agents waiting for a governance review or a release approval | Manual controls in the gate result (`card.gate.manual_controls`) |
| Guidelines and principles | Links to the AI policy, risk classification, privacy and the release criteria | [Guidelines](../../guidelines.md), `examples/governance/` |

## Visual language

| Token | Value | Use |
|---|---|---|
| Forest | `#0E3B2A` | Dark panels, logo, active filter |
| Ink | `#0E2A20` | Body text, footer |
| Accent | `#1A7A50` | Primary buttons, links, progress (5.3:1 on white) |
| Mint | `#7FD8A8` | Accents on dark panels only |
| Mint tint | `#E3F2E9` | Icon tiles, active navigation, side panel |
| Ground | `#F4F8F5` | Page background |
| Line | `#DCE7E0` | Card borders |
| Muted text | `#3A4F45`, `#5A7266` | Secondary text |

Type: Space Grotesk for headings, Inter for body text. Icons are inline stroke SVG. Touch targets are at least 44 px, and the layout stacks at phone width.

## Gaps between the design and the registry

- **States differ.** The design shows life-cycle states (in production, in testing, draft). The registry only knows running agents and whether the running service matched: `verified`, `failed`, `unverified`. Showing drafts and agents in testing needs a source other than deployment records, which the [idea](../../ideas/agent-portal.md) deliberately keeps out of the registry ("what is running, not what is planned").
- **The generated page has no script.** Filtering by state, search and approval actions need JavaScript or a server; the current page is static and served read-only by Caddy.
- **Dark mode.** The generated page follows `prefers-color-scheme`; the design is light only.

A first step that needs none of these: apply the palette and type to `STYLE` in `registry.py`, keeping the page static and the escaping as it is.
