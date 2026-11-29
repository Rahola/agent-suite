# ADR 0014: An agent farm on one server behind Cloudflare Tunnel and Access

Status: accepted

## Context

The Compose target deploys one agent that listens only on the local machine. To use the platform for real and show it to others, we need several agents on the same server, a shared portal and controlled access from the internet, without opening ports on the server or building our own gateway. Plan: [local agent farm](../ideas/local-agent-farm.md).

A farm here means **hosting**: the agents are independent of each other and only share the server, the tunnel, the sign-in and the portal. Multi-agent work, where one agent calls another, will be done separately later, so that every sub-agent stays its own tested, policy-bound agent. Ready-made multi-agent frameworks (e.g. CrewAI) are not adopted as the runtime, because their own loop would bypass policy enforcement, budgets and traces.

## Decision

1. **A farm is described in one file** (`farm.yaml`), and `agent-factory farm render` writes a directory from it: a Compose project, a Cloudflare Terraform root, a systemd timer, every agent's deployment description and a first portal page. The agents are described with the same `describe_deployment` function as on the other targets, so the bundle check, the model and variable validation and the attestation work the same way.
2. **No open ports.** The agents are published only on `127.0.0.1` (for the checks); the portal and Ollama publish nothing. The only way in is through the `cloudflared` service, which connects to Cloudflare outbound from the server.
3. **Every hostname is an Access application.** The Terraform module creates an Access application for every route with the same allow rule of e-mail addresses, and in the tunnel's settings `cloudflared` requires every request to carry that application's Access token (`origin_request.access.required`). A route therefore cannot be published without sign-in, even if a DNS record or an Access application is changed by hand. The agents' own tokens stay in use on top of this.
4. **The allow list cannot be empty**, neither in the factory nor in the module's validation.
5. **The module in this repository, the installation in its own.** `terraform/cloudflare-tunnel` is generic and is copied into the rendered directory (since ADR 0020: `infra/terraform/cloudflare-access-tunnel`). The farm file, the ids and the rendered directory belong in the user's own private installation directory, outside the development repositories (e.g. `~/runtimes/agent-suite`, not under `~/Github`), together with the built bundles. The Terraform state contains the tunnel token, so it is committed nowhere.
6. **Tunnel configuration in Cloudflare** (`config_src = "cloudflare"`). The server only needs the token (`TUNNEL_TOKEN`), not a tunnel credentials file.
7. **Continuous checking with a systemd timer.** `agent-factory farm check` checks every agent like the smoke test, records the result in the registry and refreshes the portal. The timer runs it every hour. The registry stores the agent's public URL, although the check is made locally.
8. **Ollama inside the farm or on the host.** The farm's own Ollama container publishes no port; alternatively the agents are pointed to an Ollama already running on the server. The agents find it through `OLLAMA_HOST`, which `agent-providers` now follows.
9. **Third-party images pinned to versions** (`cloudflared`, Caddy, Ollama), changeable in the farm file. All containers run locked down like a single Compose agent; Ollama needs a writable disk for its models.

9. **Tool servers (added later).** MCP servers an agent needs run in the farm as their own containers (`tool_servers:`), reachable only on the farm's network and without a route in the tunnel. Their limits (allowed host, sizes, rate) are enforced in the server, not left to the model.

## Consequences

- The farm works on any server with Docker. The only mandatory cost is a domain; Cloudflare's free tiers are enough.
- The portal is used through a browser. The agents' API is called from the command line with `cloudflared access curl`, or later with an Access service token.
- Re-rendering resets the registry state to `unverified` until the next check has run.
- The module is validated against the provider's schema, but it had not been run against a real Cloudflare account when this decision was recorded.
- Not yet: service tokens for machine-to-machine calls, an alert on a failed check, MCP services inside the farm.
