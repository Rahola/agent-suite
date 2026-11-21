# Idea: a front service for agents (registry, gateway and portal)

Status: the registry and the static portal are implemented ([ADR 0013](../adr/0013-cloud-target-registry-and-signing.md), `agent-factory registry`). The gateway and the router are still ideas. Recorded 14 Nov 2026.

A design for the portal's look is in [design/portal](../design/portal/README.md).

## The idea

When several agents run on the platform, they need one entry point: a published API through which agents are used without knowing in advance which of them handles the matter, and a view that tells which agents are running, what they can do and how they were tested.

The API is published in a controlled way, for example through a Cloudflare Tunnel or behind an IP-restricted L7 load balancer. The agents themselves are not visible outside.

## Three different things in the same idea

The idea sounds like API management (APIM), and part of it is. It is worth splitting, because the parts are of different sizes and only some are core to this project.

| Part | What it does | Do we build it |
|---|---|---|
| **Registry** | A list of running agents: purpose, capabilities, tools, owner, version, latest test result | Yes. The information is already in the spec and the test reports, so the registry comes almost for free. |
| **Portal** | A view of the registry: "these agents are running, this is how they work, these capabilities, these test results" | Yes, lightweight. At first a static page generated from the registry. |
| **Gateway** | One address, authentication, access rights, rate limits, logging, routing to the right agent | No. This is off-the-shelf technology (Cloudflare Tunnel and Access, a cloud API gateway, Envoy-based solutions). |
| **Router** | "I don't know what I need": the request is routed to a suitable agent | Later. The router is itself an agent, and it goes through the same pipeline as the others. |

## Why this fits the project

- **The registry is an extension of the Agent Spec.** Every spec already states the purpose, tools, exclusions and owner. The test report states with which policy and model the agent was approved. A registry entry is the combination of these.
- **The portal shows the evidence.** The same view that presents the agents can show the quality gate's result and the state of the manual controls. It is a governance view without a separate tool.
- **The standards exist.** There are open protocols for describing and calling agents (agent cards, A2A). Agents can also be offered as MCP tools, so they can be used directly from MCP-capable clients. Which one is used is decided at implementation time.

## Open questions

1. **The caller's identity.** The gateway authenticates the user, but whose rights does the agent act with: its own or the caller's? This is the hardest part of the idea, and it relates to the roadmap item on identity between agents and delegated rights.
2. **How it is published.** Cloudflare Tunnel and Access give per-user authentication without an open port. IP restriction is simpler but coarser, and does not say who is calling.
3. **The router's risks.** The router reads everyone's requests and chooses the agent, so it is a natural target (impersonation, prompt attacks). It needs strict thresholds for the `spoof` and `injection` domains.
4. **The registry's truth.** The registry must say what is actually running, not what is planned. So the information comes from the deployment stage, not from spec files alone.
5. **Usage and costs.** Rate limits and cost allocation per agent and per caller belong in the gateway.

## Proposed order

1. **Registry and static portal** as a by-product of the factory's deployment stage. A small job that immediately gives a view of the running agents.
2. **A gateway in front of the agents with off-the-shelf technology:** authentication, rate limits and logging.
3. **A router agent** last, when there are several agents and the identity question is solved.

Precondition: the factory's deployment stage (stage 3 of the roadmap). Before that the registry has nothing to list.
