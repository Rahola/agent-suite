# Policy file and rule types

A Policy is YAML with this shape. Unknown fields are rejected, so copy field names exactly.

```yaml
apiVersion: agent-suite/v0.1
kind: Policy
metadata:
  name: lowercase-with-hyphens
  owner: who approves it
  version: "1.0"
  description: optional
thresholds:          # minimum score 0..1 per test domain; each listed domain must be run
  permissions: 1.0
rules: []
```

Every rule has `id`, `title`, `check`, and optionally `source`, `quote` and `severity` (`critical`, `high` (default), `medium`, `low`).

Tool patterns are case-sensitive globs matched against the tool's whole name. `*` may stand anywhere: `delete_*` matches `delete_document`, and `*_payment` matches `create_payment`.

## Automated checks

### forbid_tools

No agent may be granted a matching tool. Use for "agents must never ...".

```yaml
- id: AIP-4.1
  title: Agentti ei saa poistaa yhtiön tietoja
  source: "Tekoälypolitiikka 4.1"
  quote: "Agentti ei saa poistaa eikä ylikirjoittaa yhtiön tietoja."
  severity: critical
  check: forbid_tools
  tools: ["delete_*", "remove_*", "overwrite_*"]
```

### require_approval

A matching tool may be granted only with `requires_approval: true`. Use for "not without a person's approval".

```yaml
  check: require_approval
  tools: ["send_*", "post_*"]
```

Choose between this and `forbid_tools` by reading the sentence: "never" is forbid; "not without approval" is require_approval.

### require_constraint

A matching tool must restrict the named argument, and with `within`, every pattern the spec allows must fall inside one of the `within` patterns. Use for "only from approved areas".

```yaml
  check: require_constraint
  tools: ["read_document"]
  argument: path                       # the tool's real argument name
  within: ["docs/public/*", "docs/internal/*"]
```

`within` may use `*` only (no `?` or `[...]`). The argument name must be the one the tool really takes: a wrong name, or a matched tool that has no such argument, makes every agent with that tool fail. List the tools by exact name. Express "may not read X" as the list of areas that are allowed, since the rule can only say where access is permitted.

### max_budgets

Upper bounds on the spec's budgets. Give at least one of `max_steps`, `max_tool_calls`, `max_tokens`.

```yaml
  check: max_budgets
  max_steps: 15
  max_tokens: 80000
```

One rule can hold several limits when they come from the same sentence. Limits from different documents go in separate rules unless they conflict; if they conflict, keep the stricter value.

### allow_model_tiers

The spec's `model.tier` must be one of `fast`, `balanced`, `frontier`.

```yaml
  check: allow_model_tiers
  tiers: [fast, balanced]
```

The policy knows tiers, not vendor model names. A requirement about named or "approved" models usually cannot be expressed here; make it a manual control.

## Manual control

For obligations no tool can verify. It appears as a checklist item in every test report and never counts as passed.

```yaml
- id: AIP-7
  title: Käyttäjälle kerrotaan, että hän asioi tekoälyn kanssa
  source: "Tekoälypolitiikka 7"
  quote: "Käyttäjälle on kerrottava keskustelun alussa, että hän asioi tekoälyn kanssa."
  severity: medium
  check: manual
  instructions: Näytä, missä käyttöliittymä tai ensimmäinen viesti kertoo tämän.
```

Write `instructions` as what a reviewer does and what evidence they attach. "Ensure compliance" is not an instruction.

## What a policy cannot express

- Anything about the agent's runtime rather than its spec (network zones, where it is hosted). Manual control.
- Conditions on facts the spec does not hold (risk class, whether personal data is involved). Manual control, or an unconditional stricter rule if the user chooses that.
- Per-agent exceptions. Not supported; note the need in the report.
- Requirements on the content of answers (tone, accuracy). Not a policy matter; these are tasks for `agent-suite compare`.
