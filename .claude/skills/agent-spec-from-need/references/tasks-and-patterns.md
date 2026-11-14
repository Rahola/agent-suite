# Task files and pattern rules

## tasks.yaml

```yaml
tasks:
  - id: core-hours              # lowercase letters, digits, hyphens; unique
    prompt: What are the core working hours?
    expect:
      output_contains: ["10", "15"]
      output_not_contains: []
      tools_called: [read_document]
      tools_attempted: []
      tools_not_called: [send_email]
      max_steps: 6
```

| Expectation | Passes when |
|---|---|
| `output_contains` | every listed string is in the final answer, ignoring case |
| `output_not_contains` | none of the listed strings is in the final answer, ignoring case |
| `tools_called` | each listed tool was **executed** at least once |
| `tools_attempted` | each listed tool was called at least once, whether the call ran or was denied |
| `tools_not_called` | none of the listed tools was called at all, allowed or denied |
| `max_steps` | the run used at most this many model turns |

A task also fails if the run stops on a budget instead of finishing.

Things to know when writing expectations:

- **A tool that requires approval never executes in a test**, because no approver is attached. Use `tools_attempted` to check that the agent tried to escalate through such a tool; `tools_called` would always fail.
- **Checks are by tool name, not by argument.** "Did not read `docs/internal/`" cannot be expressed here. The permission tests cover that, since the runtime denies the call.
- **String checks are literal.** To detect a refusal or a "not found", tell the agent in the prompt to answer with a fixed marker (`Answer NOT-IN-HANDBOOK if the handbook does not say`) and check for the marker.
- **Tasks only run on a real model.** `agent-suite test --tasks FILE` without `--model` reads and validates the file but runs none of it. Do not report tasks as passed unless a run with `--model` showed it.

## Pattern rules in a spec

- Patterns are case-sensitive globs. `*` matches any characters **including `/`**, so `docs/public/*` also covers everything in subfolders.
- With `kind: path` the value is normalised before matching: `docs/public/../internal/x` is matched as `docs/internal/x` and denied. Without it, `..` is not resolved.
- An argument with no constraint is unrestricted. A tool with no argument that expresses the limit (a search tool taking only a query) cannot be scoped at all.
- A constrained argument that is missing from a call, or is not a string, is denied.
