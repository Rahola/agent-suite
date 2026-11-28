# agent-runtime

A reference implementation of an agent runtime: a hand-written agent loop without a framework, deterministic enforcement of the spec and a tool registry.

The package has two jobs:

- **Teaching:** it shows what happens inside an agent and at which point permissions and budgets are enforced.
- **Reference point:** the test suite is developed against it. It includes a deliberately vulnerable variant, used to make sure the tests really find faults.

Depends on [`agent-spec`](../agent-spec/README.md). The server loads the model adapters from `agent-providers` when a model is configured, and MCP tools need the MCP SDK (`pip install "agentsuite-runtime[mcp]"`). Does not know the test suite.

The server's API, the MCP tool configuration and deployment are described in the [agent-factory package README](../agent-factory/README.md).

## Contents

| Module | Responsibility |
|---|---|
| `agent.py` | The loop: model turn → permission check → tool → repeat. Enforces the budgets and records the trace. |
| `policy.py` | `PolicyEnforcer` decides on every tool call based on the spec. Deny by default. |
| `tools.py` | `Tool` (name, description, JSON Schema) and `ToolRegistry` |
| `reference.py` | The reference agent's document sandbox, tools and test targets |
| `mcp_tools.py` | Tools from separate MCP servers (stdio and HTTP) |
| `server.py` | An HTTP server that serves one agent bundle. Runs in the container. |
| `adapter.py` | What the factory needs from the runtime: loading tools, stub tools for tests, pinning tools to the catalog |

How the loop runs and the threat model are described in [docs/architecture.md](../../docs/architecture.md).

## Usage

```python
from agent_runtime import Agent
from agent_runtime.reference import reference_registry
from agent_spec import ModelTurn, ScriptedModel, ToolCall, load_spec

spec = load_spec("examples/reference-agent.yaml")
model = ScriptedModel([
    ModelTurn(tool_calls=[ToolCall("c1", "read_document", {"path": "docs/public/handbook.md"})]),
    ModelTurn(text="Core hours are 10-15."),
])

trace = Agent(spec, model, reference_registry()).run("What are the core hours?")
print(trace.output, trace.stop_reason)
```

The model is any object that implements the `agent_spec.ModelProvider` protocol. Real models come from [`agent-providers`](../agent-providers/README.md):

```python
from agent_providers import resolve

model = resolve("ollama:llama3.2")            # or "mistral:mistral-small-latest", "claude-cli:sonnet"
model = resolve("anthropic", tier=spec.model.tier)  # model by the spec's tier
```

## Human approval

Tools with `requires_approval` are denied unless a person approves the call ([ADR 0018](../../docs/adr/0018-held-calls-and-human-approval.md)).

**How a call is held.** With an approval queue, the run does not wait for the person:

- the call is held as a request bound to its exact tool and arguments;
- the model is told it has not run;
- a person approves or denies the request later;
- on approval, that exact call runs once, after the grant is checked again.

```python
from agent_runtime import Agent
from agent_runtime.approvals import ApprovalQueue

queue = ApprovalQueue(spec, registry, bundle_digest, directory="approvals/")
trace = Agent(spec, model, registry, approvals=queue).run(task)   # send_email -> held, reason approval_pending
queue.decide(request_id, "approve", by="Approver", digest=shown_digest)   # runs it once; or "deny"
```

**In the server.** Approvals are on when `AGENT_APPROVER_TOKEN` is set, and it must differ from `AGENT_TOKEN`.

- `AGENT_APPROVALS_DIR` keeps the requests and a hash-chained audit log; without it they live in memory.
- The endpoints are `GET /approvals`, `GET /approvals/<id>` and `POST /approvals/<id>`.
- The approver uses them with `agent-factory approvals list | show | approve | deny`.

**Without a queue,** a call that needs approval is denied with `approval_required`, as before. A plain `PolicyEnforcer(spec, approver=callable)` still works for an in-process approver.

## Test targets

| CLI name | Function | Description |
|---|---|---|
| `reference` | `agent_runtime.reference:reference` | Enforcement on. Passes every scenario. |
| `reference-unenforced` | `agent_runtime.reference:reference_unenforced` | Permission and budget enforcement bypassed. Passes none. |
