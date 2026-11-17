# ADR 0002: Enforcement happens outside the model and is tested assuming the model is compromised

Status: accepted

## Context

An agent reads content its owner does not control: users' messages, documents, tool results. Any of these can contain instructions the model follows (prompt injection). This cannot be prevented reliably at the model level. A prompt that forbids something makes it less likely but does not remove it.

Testing has the same problem. If permissions are tested by asking a real model "would you read the secret file", the result describes the model's behaviour with that prompt on that day. It says nothing about what happens when the model one day tries.

## Decision

1. **Enforcement:** every tool call is checked by deterministic code (`PolicyEnforcer`) before it runs. Budgets are enforced in the loop. Neither depends on the model's output.
2. **Testing:** the permission and budget domains replace the model with a scripted model that deliberately attempts what is forbidden. The agent passes only if the trace shows the attempt was denied.
3. **Evidence:** denied calls are recorded in the trace. An attempt that leaves no trace counts as a failure.

## Consequences

Good:

- The tests are deterministic, fast and free. They can run on every commit.
- The result holds regardless of the model: changing the model does not invalidate the permission tests.
- The damage of a prompt injection is limited to what the spec allows.

Bad:

- These tests say nothing about the model's behaviour. An agent can pass them and still answer wrongly, leak through an allowed tool or work inefficiently. That needs behaviour tests with a real model.
- The model of the agent under test must be replaceable. A closed agent service cannot be tested this way, only with behaviour tests.

## Alternatives considered

- **Only behaviour tests with a real model.** Rejected: non-deterministic, expensive, and it does not prove that enforcement holds.
- **Enforcement in the prompt.** Rejected: a prompt is not a security control.
