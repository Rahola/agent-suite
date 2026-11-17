# ADR 0003: One repository, four packages with one-way dependencies

Status: accepted

## Context

The repository holds three things with different life cycles: the shared contract (Agent Spec and trace), the agent runtime and the test suite. A fourth, the Agent Factory, is coming. The original implementation kept everything in one Python package, in which the test suite imported types directly from the agent loop's modules.

The question was whether the test suite and the factory should be split into their own repositories right away.

## Decision

Keep one repository, but split the code into independently installable packages:

| Package | Distribution name | May import |
|---|---|---|
| `agent_spec` | `agentsuite-spec` | nothing from this repository |
| `agent_runtime` | `agentsuite-runtime` | `agent_spec` |
| `agent_testsuite` | `agentsuite-testsuite` | `agent_spec` |
| factory (coming) | | `agent_spec`; calls the test suite in the pipeline |

Rules:

1. **The test suite does not import the runtime.** Everything it needs from the agent under test is defined in `agent_spec` (`Target`, `ModelProvider`, `Trace`).
2. **The semantics of the spec live in one place.** Constraint matching is the method `ArgConstraint.matches`, used by both enforcement and the test suite.
3. **The boundaries are enforced mechanically.** `tests/test_architecture.py` reads every package's imports and fails on a forbidden direction.
4. **The CLI's built-in targets are names, not imports.** `--target reference` is loaded at run time from the string `agent_runtime.reference:reference`.

## Consequences

Good:

- A spec change and its effects on the runtime and the tests are made in one PR. This matters as long as the spec changes often.
- Splitting a package into its own repository later is a matter of moving a directory.
- The test suite's independence is proven by a test in which the agent shares no code with the reference implementation.

Bad:

- `agent_spec` contains more than the spec (the trace and the contract). If these start to change at different paces, they are split into packages of their own.
- The packages are not published to a package registry, so they are always installed together with `requirements-dev.txt`. A sibling package must not be installed from a registry by name before the names have been reserved.
- `ScriptedModel` is a test helper in the contract package. It is there because both the runtime's tests and the test suite need it, and neither may depend on the other.

## When the repository is split

When one of these happens:

- The Agent Spec has been stable for a few months and gets version 1.0.
- Someone wants to use the test suite without this repository.
- The factory's IaC modules need their own release cadence or their own access rights.

`agent-spec` goes first, because everything else depends on it.

## Alternatives considered

- **Separate repositories right away.** Rejected: every spec change would need three PRs and a release, and the factory had no code yet.
- **One package, boundaries only by agreement.** Rejected: the boundaries were already broken in the first version.
