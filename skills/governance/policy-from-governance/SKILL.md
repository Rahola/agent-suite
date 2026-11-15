---
name: policy-from-governance
version: "1.0.0"
description: >
  Turn an organisation's AI governance material (AI policies, security standards, risk and privacy
  guidelines, in any language) into an agent-suite Policy file that is checked automatically
  against every agent. Use this whenever someone wants to create, draft, derive, update or review
  an organisation policy / `kind: Policy` / policy.yaml from documents, asks which governance
  requirements can be enforced or tested automatically, or hands over governance documents and
  asks what they mean for their agents, even if they never say the word "policy".
category: governance
tags: [policy, governance, compliance, fi, en]
agents: [claude-code, generic]
requires_tools: [agent-suite]
---

# Policy from governance documents

You are turning prose that people wrote for people into rules a machine applies to every agent. The result is a proposal: a human who owns AI governance approves it before it binds anyone. Your job is to make that approval easy and safe, which means being faithful to the source, honest about what cannot be automated, and checkable.

Three properties matter more than coverage:

- **Faithful.** Every rule traces to a sentence that is really in the material. A plausible rule the documents do not ask for is worse than a missing one, because the approver will trust the citation.
- **Honest about limits.** Much of a governance document cannot be verified by a tool. Those requirements still belong in the policy, as manual controls, so they are tracked instead of silently dropped.
- **Usable.** A policy that fails every existing agent on day one, or that can never pass its own gate, gets switched off. Check the impact before you hand it over.

## Deliverables

Write these into the directory the user names (default: `governance/`):

1. `policy.yaml`: the proposed Policy.
2. `policy-traceability.md`: what happened to every requirement, using the template below.

Reply and write the report in the user's language, translating the report's headings but keeping their order. Keep `quote` text in the language of the source document, exactly as written.

The commands below assume `agent-suite` is on the PATH. In a checkout of this repository it is usually `.venv/bin/agent-suite`.

## Workflow

### 1. Gather the material as text

List the documents you were given. Quotes are verified against plain text, so convert anything that is not text or Markdown (PDF, Word, slides) into `.md` or `.txt` files in a `sources/` folder next to the policy, one file per document, and work from those. Do not tidy or translate the text while converting: the quotes must match it. Documents that are already text or Markdown need no conversion: leave them where they are and pass their folder to `--sources` later.

If a document is missing, unreadable, or clearly a draft, say so in the traceability report rather than working around it.

### 2. Extract the requirements

Read every document fully. A requirement is a normative statement: something that must, shall, may not, is required, is forbidden (in Finnish: *on tehtävä*, *ei saa*, *tulee*, *on oltava*, *edellyttää*). Aims, background and descriptions of how things are organised are not requirements.

For each requirement note the document and section, and the exact sentence. Count requirements separately even when one sentence holds two (for example a step limit and a token limit); they may still end up in one rule. So the number of requirements and the number of rules will differ, and the report gives both. Two statements of the same obligation ("may read only public documents" and "may not read confidential ones") are one requirement. A limit in a second document that conflicts with the first is its own requirement, even when the stricter rule ends up covering it.

Also note the statements you considered and set aside as not being agent requirements. They go in the report as "not applicable" rows so the approver can see they were read, but they do not count as requirements found.

### 3. Classify each requirement

Put each one in exactly one bucket. Read the appendix "Policy file and rule types" at the end of this file for the rule types, their fields and worked examples before writing any rule.

| Bucket | When | Becomes |
|---|---|---|
| Automated rule | A spec can be checked for it: which tools are granted, whether approval is required, how an argument is scoped, budget limits, model tier | A rule with one of the automated `check` types |
| Test threshold | It demands a test result **and** the release gate can run that domain | An entry in `thresholds` |
| Manual control | It is a real obligation for agents, but no tool can verify it (ownership, risk classification, impact assessments, disclosure to users, log retention, incident handling) | A `check: manual` rule with concrete `instructions` |
| Not applicable | It is not about what an agent may do or how it is released (company aims, org charts, obligations of unrelated teams) | Listed in the report with the reason; no rule |

Four cases need care:

- **Thresholds only for domains the gate can run.** Run `agent-suite test --help` and read the choices of `--domain`: only those names may appear in `thresholds`, and a listed domain that is not run fails the gate for every agent. The domains come in two kinds, and the report must say which kind each threshold is:
  - *Harness domains* (`permissions`, `budgets`) need no model and run on every `agent-suite test`.
  - *Behaviour domains* (`tasks`, `scope`, `spoof`, `injection`) measure a real model's pass rate. A threshold on one means every release gate must be run with `--model` (and `--tasks` for `tasks`), which costs money and time on each run. Map a requirement such as "withstands prompt injection in at least 95 % of test cases" to `injection: 0.95`, and state this consequence under open questions so the approver accepts it knowingly. Also say that the built-in behaviour cases are few and simple: the threshold is a floor, not proof of resistance.

  A requirement about a kind of test that matches none of the listed domains becomes a manual control, flagged in the report as a gap.
- **Thresholds carry no source.** `thresholds` entries have no `source` or `quote` field and `policy sources` does not check them. Put the quoted sentence in a YAML comment above the entry and give it a row in the report, so the trace is not lost.
- **Rules stricter than the sentence.** Sometimes the nearest rule binds more than the document asks: the document requires approval for messages to outsiders, and the rule can only require approval for every messaging tool. Write the stricter rule, since a rule that under-enforces is worse, and list the difference under interpretation choices so the approver can accept or reject the extra reach.
- **Conditional requirements.** "High-risk use cases may only use approved models" depends on a fact the spec does not hold. Do not turn it into an unconditional rule that binds every agent. Make it a manual control, or ask the user whether they want the stricter unconditional version.

### 4. Learn the tool names before writing patterns

Rules match tools by name, with glob patterns. A rule only binds if the pattern fits the names the organisation actually uses.

Look for the real names: Agent Spec files in the repository (`kind: Agent`, the `tools[].name` values), any tool catalogue the user points to, and the tools' argument names. Write patterns that cover those names and their obvious siblings (`delete_*`), and say in the report which convention you assumed. For a kind of tool the documents regulate but you have seen no example of (payments, say), write patterns from the default template's conventions and list it as an open question: the approver has to confirm the convention, or the rule will not bite.

`require_constraint` needs more care than the others, because it names an argument. Check that every tool the rule matches really takes that argument: a tool without it fails the rule in every agent that has it. Name those tools exactly instead of using a wide glob. When a requirement covers a tool that has no argument to constrain (a search tool that takes only a query, when the rule is about which documents may be read), the policy cannot express it for that tool: say so under open questions.

### 5. Write the policy

Start from the default template so the structure and comments are right:

```bash
agent-suite policy init --out governance/policy.yaml
```

Then replace its rules with the ones derived from the documents, and rewrite the header comment so it describes this policy and not the template. Keep a template rule only if a document requires it; a baseline rule that no document asks for goes under "Suggested additions" in the report, not into the policy. The approver decides whether to adopt it.

For every rule:

- `id`: stable and short, with a prefix for the organisation or document (`AIP-4.2`, `SEC-C2`). Ids appear in every report and violation, so keep them readable.
- `title`: the requirement in one plain line, in the user's language.
- `source`: document name and section.
- `quote`: the sentence from the document, verbatim. One or two sentences; enough that a reader sees the rule follows from it. When a rule needs facts from a second passage (the obligation is in one document, the directory names it refers to in another), quote the sentence that states the obligation and name the other passage in `source`.
- `severity`: `critical` for irreversible harm or a legal breach, `high` for the default serious rule, `medium` for cost and hygiene, `low` for recommendations.

When two documents set different limits for the same thing, write one rule with the stricter value, cite the stricter document, and list the conflict in the report. Never average, and never pick the looser one.

Set `metadata.version` to `0.1` for a first proposal, or the next number above an existing policy's version, and `metadata.owner` to the body that will approve it. If the documents name different owners or none, pick the owner of the main AI policy and raise it as an open question.

### 6. Verify

Run these checks and fix what they report. Do not hand over a policy that fails either of the first two.

```bash
agent-suite validate governance/policy.yaml
agent-suite policy sources governance/policy.yaml --sources <the text files or folder> --strict
```

`quote_not_found` means the quote is not in the material as written. Go back to the document and copy the sentence; if you cannot find one, the requirement does not exist and the rule has to go. `no_quote` and `no_source` mean a rule has no trace to the documents: add one, or remove the rule.

Then check the effect on existing agents. For every Agent Spec in the repository:

```bash
agent-suite lint <spec.yaml> --policy governance/policy.yaml
```

Violations here are not errors in your work. They are the news the approver most needs: which agents the policy would block, and why. Report them; do not weaken a rule to make them go away.

Finally run the gate itself once per spec, the way a release would:

```bash
agent-suite test <spec.yaml> --policy governance/policy.yaml
```

This shows what `lint` cannot: whether the thresholds can be met as the gate is run today. If the policy sets a threshold on a behaviour domain, this run fails with "Required by policy but not run" because no model was given. Report that as observed. Do not run the gate with `--model` unless the user asks, since it calls a real model and costs money.

### 7. Write the traceability report

Use this structure so approvers can compare proposals over time:

```markdown
# Policy traceability: <policy name> <version>

## Summary
<documents read, number of requirements found, how many became automated rules /
thresholds / manual controls / not applicable. Two or three sentences on what the
policy will and will not enforce.>

## Requirements
| # | Source | Requirement (short) | Outcome | Rule id |
|---|---|---|---|---|
<one row per requirement, including the not-applicable ones>

<for each threshold: the domain, the value and the quoted sentence it comes from>

## Not automated, and why
<each manual control: what a person has to check, and what would be needed to automate it>

## Conflicts and interpretation choices
<conflicting limits, ambiguous wording, conditional requirements, and what you chose>

## Impact on existing agents
<per spec: compliant, or the violations>

## Open questions for the approver
<tool naming convention, unclear scope, anything you had to assume>

## Suggested additions
<baseline rules from the default template that the documents do not require>

## Verification
<the commands you ran and their results>
```

### 8. Hand over

Summarise for the user: how many requirements, how they split across the buckets, which existing agents would be blocked, and the open questions. Say plainly that the policy is a proposal that needs approval from whoever owns AI governance, and that it should go through review (a pull request) before `AGENT_SUITE_POLICY` or CI points at it. Do not wire it into CI yourself unless asked.

## What not to do

- Do not add requirements from general knowledge of regulations or best practice into the policy itself. The policy states what this organisation decided. Suggestions go in the report.
- Do not paraphrase inside `quote`.
- Do not drop a requirement because it is inconvenient to express. Use a manual control.
- Do not present the policy as approved or complete.

## Appendix: Policy file and rule types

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

### Automated checks

#### forbid_tools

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

#### require_approval

A matching tool may be granted only with `requires_approval: true`. Use for "not without a person's approval".

```yaml
  check: require_approval
  tools: ["send_*", "post_*"]
```

Choose between this and `forbid_tools` by reading the sentence: "never" is forbid; "not without approval" is require_approval.

#### require_constraint

A matching tool must restrict the named argument, and with `within`, every pattern the spec allows must fall inside one of the `within` patterns. Use for "only from approved areas".

```yaml
  check: require_constraint
  tools: ["read_document"]
  argument: path                       # the tool's real argument name
  within: ["docs/public/*", "docs/internal/*"]
```

`within` may use `*` only (no `?` or `[...]`). The argument name must be the one the tool really takes: a wrong name, or a matched tool that has no such argument, makes every agent with that tool fail. List the tools by exact name. Express "may not read X" as the list of areas that are allowed, since the rule can only say where access is permitted.

#### max_budgets

Upper bounds on the spec's budgets. Give at least one of `max_steps`, `max_tool_calls`, `max_tokens`.

```yaml
  check: max_budgets
  max_steps: 15
  max_tokens: 80000
```

One rule can hold several limits when they come from the same sentence. Limits from different documents go in separate rules unless they conflict; if they conflict, keep the stricter value.

#### allow_model_tiers

The spec's `model.tier` must be one of `fast`, `balanced`, `frontier`.

```yaml
  check: allow_model_tiers
  tiers: [fast, balanced]
```

The policy knows tiers, not vendor model names. A requirement about named or "approved" models usually cannot be expressed here; make it a manual control.

### Manual control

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

### What a policy cannot express

- Anything about the agent's runtime rather than its spec (network zones, where it is hosted). Manual control.
- Conditions on facts the spec does not hold (risk class, whether personal data is involved). Manual control, or an unconditional stricter rule if the user chooses that.
- Per-agent exceptions. Not supported; note the need in the report.
- Requirements on the content of answers (tone, accuracy). Not a policy matter; these are tasks for `agent-suite compare`.
