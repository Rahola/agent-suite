# ADR 0001: The Agent Spec is the shared contract of the factory and the test suite

Status: accepted

## Context

The goal is two systems: a factory that produces agents and a test suite that tests them. If each has its own idea of what an agent may do, they drift apart: the factory grants a permission the test suite does not know about, or the test suite requires a constraint the factory cannot build.

The description must also be platform-independent. It must not contain the concepts of any cloud, framework or model provider.

## Decision

An agent is described in one declarative file (the Agent Spec). The factory reads it to produce the runtime environment, and the test suite reads the same file to derive the tests and the acceptance thresholds.

- The source of truth is a pydantic model. The JSON Schema is generated from it.
- Unknown fields are rejected.
- A field is added to the spec only when something enforces or tests it.
- The model is expressed as a capability tier, not a product name.

## Consequences

Good:

- Tests are derived from the spec. A new tool grant brings its tests with it.
- A finding can point to a place in the spec, and a fix recommendation can be a spec change.
- Reviewing the spec (a pull request) is a natural place for human approval.

Bad:

- The spec is a breaking interface for two systems. Changes need versioning.
- Not everything can be expressed declaratively. Complex permission rules (e.g. per-user data) need an extension mechanism that has not been designed yet.

## Alternatives considered

- **The framework's own configuration** (e.g. an agent framework's YAML). Rejected: it ties the agent to the framework and covers neither permissions nor thresholds.
- **Separate files for the factory and the test suite.** Rejected because of the drift described above.
