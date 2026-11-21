# ADR 0011: Deployment through target adapters, tools as MCP services, tests with stub tools

Status: accepted

## Context

The factory's first two stages produced an image, but three things were missing: the image had to be run by hand, the agent's tools were Python code inside the runtime (so only the example tools worked out of the box), and the model's behaviour could not be tested against the container.

MCP tools brought up two new risks:

1. The harness tests call granted tools repeatedly (e.g. a call flood). Against a real service that would mean real calls on every build.
2. The model reads the tool's description and schema. An MCP server can change them after review and steer the agent that way.

## Decision

1. **Deployment is a target adapter.** `agent-factory deploy` writes a platform-neutral deployment description (`deployment.json`) and the target's files. The first target is Docker Compose on one machine.
2. **The Compose target is locked down by default:** read-only file system, no Linux capabilities, no privilege escalation, no root user, published only on the local machine, token required. Test mode cannot be enabled in a deployment.
3. **A smoke test verifies the deployment.** `agent-factory smoke` checks that the tested bundle (digest) is running, with the right model, test mode off and the token required.
4. **Credentials travel only as environment variable names.** The values are in a `.env` file that is not committed.
5. **Tools can be MCP services.** A tools configuration lists the servers (stdio or HTTP). The address and token are given by environment variable name, because they change per environment. Enforcement does not change: every call is checked against the spec before it goes to the server.
6. **A scripted run uses stub tools.** The build stage's gate and the scripted runs of test mode never call a real tool. The harness tests measure which calls are let through, not what the tools do.
7. **Tools are pinned to the catalog.** If the bundle contains a tool catalog, the description and schema of the granted tools must match it exactly, both at build time and when the container starts. Otherwise building and starting are refused.
8. **A stdio server sees only the named environment variables.**
9. **Behaviour tests against a container use the container's own model** (`--model deployed`). They call real tools, so they are run against a test or staging environment.

## Consequences

Good:

- The chain works end to end: need, spec, bundle, image, deployment, verification.
- Custom tools no longer need a custom runtime image.
- The biggest risk of test mode went away: a script cannot reach real tools.
- A tool description that changed after review stops the agent.

Bad:

- **Pinning is strict.** Even a small wording change in a tool's description stops the agent until the catalog is updated and the bundle rebuilt. This is intended, but it needs a process for tool changes.
- **Pinning does not cover the tool's implementation.** A server can change its behaviour without changing the description.
- **Stub tools do not reveal the tool's own faults.** That needs behaviour tests with a real model and real tools.
- **The Compose target only handles the agent.** MCP services, the network between them and TLS are left to the user.
- **Building needs a connection to the MCP services** to read the tool catalog.
- **One new dependency:** the MCP SDK in the runtime (optional, loaded only with MCP tools).

## Alternatives considered

- **Our own lightweight MCP client.** Rejected: the protocol is evolving, and the official SDK follows it.
- **Harness tests against real tools.** Rejected: a test must not load or change a real system.
- **A warning instead of pinning.** Rejected: a warning nobody reads does not stop a steered agent.
