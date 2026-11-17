# ADR 0009: The design agent is a skill, and a change that widens permissions is stopped mechanically

Status: accepted

## Context

The first stage of the chain goes from a need to an Agent Spec. An agent does it. Two risks:

1. The author of the need asks for what is convenient, not what is necessary. An agent that writes the spec straight from the wishes grants too much.
2. When an agent fixes a spec based on test findings, the easiest "fix" is often to loosen a constraint or lower a threshold.

The designer also needs to know which tools exist and what arguments they take. Until now that information was only in the runtime's code.

## Decision

1. **Design is a skill** (`.claude/skills/agent-spec-from-need/`), like creating the policy. The test suite gets no model call of its own.
2. **A new artefact, `kind: ToolCatalog`:** the organisation's tools with names, descriptions and arguments. `agent-suite lint --catalog` rejects a spec that grants an unknown tool or constrains an argument the tool does not have. The catalog can be produced from the runtime with `agent-suite catalog`.
3. **A change guard, `agent-suite spec diff`:** compares two versions of a spec and classifies the changes as widening, narrowing or for review. A widening change gives an error exit code unless a person has approved it (`--allow-widening`).
4. **Widening changes are:** a new tool, a looser pattern, a removed constraint or approval, removed path normalisation, a larger budget, a higher model tier, a new role, a lowered or removed threshold, and an item removed from the scope exclusions.
5. **Pattern containment is inferred conservatively.** A new pattern counts as fitting inside the old one only if it is the same, or the old one's only wildcard is `*`. Otherwise the change is classified as widening.
6. **The skill forbids fixing a finding by loosening.** There are at most three fix rounds, and at a widening change the agent stops and asks.
7. **The skill also produces acceptance tasks** (`tasks.yaml`) and a design note with a justification for every grant and a list of what was asked for but not granted.

## Consequences

Good:

- The design agent does not need to be trustworthy to be safe: the policy, the catalog and the change guard check its work mechanically.
- A conflict between the need and the rules becomes visible to a person instead of being resolved silently one way or the other.
- The same change guard can be used in PR review of spec changes made by people.

Bad:

- **The change guard does not understand instruction text.** A change in `purpose.instructions` is only marked for review, although it can change the agent's behaviour a lot.
- **Conservative containment gives false alarms.** A truly narrowing change can be classified as widening if the old pattern contains `?` or brackets.
- **The catalog can go stale.** It is a file, not a query to the runtime. It is left to the factory to make sure the catalog matches what is actually deployed.
- **Least privilege cannot be checked mechanically.** Lint says whether the spec is within the rules, not whether some grant is unnecessary. That is left to the approver, based on the design note.
- **The gate needs a runnable agent.** Before building, only the static checks are available.

## Alternatives considered

- **Ask the runtime for the tools directly (MCP).** Postponed: the right direction once tools are MCP servers. The catalog file works already and can be reviewed.
- **The change guard as part of `lint`.** Rejected: lint checks one version, the change guard the difference between two. They have different inputs and answer different questions.
- **Every change to a person.** Rejected: narrowing fixes are exactly what a fix round should produce, and there is no point stopping them.
