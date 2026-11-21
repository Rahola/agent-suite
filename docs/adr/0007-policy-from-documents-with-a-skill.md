# ADR 0007: The policy is created from governance documents with an agent skill, and quotes are checked mechanically

Status: accepted

## Context

ADR 0005 decided that governance documents do not drive the tests directly: they are turned once into a Policy file that a person approves. It left open who writes the file and how to make sure it matches the documents.

Interpreting documents is a language model's job. A language model can, however, invent a requirement that is not in the document, or rephrase it so that the meaning changes. The approver relies on the source reference, so a wrong reference is worse than a missing rule.

## Decision

1. **An agent does the interpretation, guided by a skill**, not a model call built into the test suite. The skill lives in `.claude/skills/policy-from-governance/`. The test suite stays deterministic and needs no model to handle the policy.
2. **Every rule has a `quote`: a verbatim quotation from the source document.** The command `agent-suite policy sources` checks that the quote appears in the material. The check ignores letter case, line breaks and Markdown emphasis, but not the wording.
3. **The skill sorts the requirements into four buckets:** automatic rule, test threshold, manual control, and "does not apply to agents". Every requirement ends up in the traceability report, including those that do not become rules.
4. **The skill adds nothing to the policy that the documents do not require.** General good practices go to the report as suggestions.
5. **In a conflict the stricter value is chosen**, and the conflict is recorded in the report.
6. **The impact on existing agents is reported** by running `agent-suite lint` for every spec. A rule is not loosened because some agent breaks it.
7. **A default template** (`agent-suite policy init`) is the starting point for an organisation that has no material of its own. Its rules point to general frameworks (OWASP, EU AI Act, NIST AI RMF, GDPR).
8. **The result is a proposal.** The skill does not wire the policy into CI or present it as approved.

## Consequences

Good:

- An invented or rephrased requirement is caught mechanically before a person sees the proposal.
- The approver gets one report: what is enforced, what is not, which agents would be caught and what had to be assumed.
- The same skill works with any agent that can read the instructions and run commands.

Bad:

- **The quote check only proves that the sentence is in the material.** It does not prove that the rule follows from the sentence, or that the rule's type and tool patterns are right. That is left to the approver.
- **Coverage cannot be checked mechanically.** If the agent skips a requirement entirely, no command notices. The traceability report makes the gap visible only if the reader compares it with the document.
- **Rules bind tools by name.** If the organisation's tools do not follow a naming convention, a rule matches nothing.
- **PDF and Word files must be converted to text before the check.** Conversion errors (hyphenation, tables) can make the quote check fail.
- **The default template's references to frameworks are indicative**, not a legal assessment.

## Alternatives considered

- **`agent-suite policy generate` with its own model call.** Rejected for now: it would bring a mandatory model dependency into the test suite and a prompt that is harder to review and edit than a skill.
- **No quotes, only a reference to the section.** Rejected: a section reference cannot be checked mechanically.
- **A semantic equivalence check with a second model.** Postponed: it would be a judge model that needs calibration.
