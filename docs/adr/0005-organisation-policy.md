# ADR 0005: The organisation Policy is an artefact of its own and sets the floor for thresholds

Status: accepted

## Context

The intended chain is: a design agent writes the Agent Spec, the factory builds the agent, the test suite tests it, and an agent that passes is released. On top of this, the organisation's AI governance documentation must influence what is checked.

Until now the spec set its own pass thresholds (`evals.thresholds`). When an agent writes the spec, it could lower the bar itself. Also, the organisation's rules apply to all agents, so they do not belong in a single agent's spec.

## Decision

1. **A new artefact, `kind: Policy`.** A machine-readable file that applies to all agents. It is defined in the `agent-spec` package, because the design agent, the factory and the test suite all need it.
2. **The policy sets the floor for thresholds.** A spec may raise a threshold, not lower it. A value that is too low in the spec is a violation, and the floor applies anyway.
3. **A domain the policy requires must be run.** If a run does not cover it, the gate does not pass. This also applies to domains the test suite does not implement yet.
4. **Checking a spec against the policy is static** (`agent-suite lint`). It needs neither an agent nor a model, so it can run as soon as the spec exists.
5. **There is a limited set of rule types**, not a general expression language: `forbid_tools`, `require_approval`, `require_constraint`, `max_budgets`, `allow_model_tiers` and `manual`.
6. **Governance documents do not drive the tests directly.** A later configuration stage proposes a Policy file from the documents, and a person approves it. After that, every check is derived from the approved file, without a model.
7. **What cannot be checked mechanically is recorded as a `manual` rule.** These appear in the report as a checklist and never count as passed.
8. **The report carries provenance:** the suite's version and the digests of the spec and the policy.

## Consequences

Good:

- The design agent cannot weaken its own evaluation.
- A large part of the governance requirements is settled before anything is built or run.
- The same policy and the same spec always give the same result, and every rule points to its source.
- Manual controls stay visible, so the report does not give a false picture of coverage.

Bad:

- The limited rule set does not cover everything. A new rule type needs a code change.
- The `within` patterns of a `require_constraint` rule may only use the `*` wildcard. The limitation is needed for the containment check to be reliable.
- The policy checks the spec, not the runtime. That the runtime follows the spec is proven by the test suite.

## Alternatives considered

- **Governance documents directly to a model on every run.** Rejected: the result would vary from run to run, and the interpretation could not be reviewed.
- **The organisation's rules copied into every spec.** Rejected: the rules drift apart, and the spec's author can change them.
- **A general policy language (e.g. Rego).** Rejected for now: a heavy dependency for six rule types. It can be adopted if the number of rule types grows.
