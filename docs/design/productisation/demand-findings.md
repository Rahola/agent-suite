# Demand findings: first interview with the repository owner

Status: **findings**, recorded with the [interview framework](demand-interviews.md). One in-depth interview so far (segment S0: maintainer and first internal user). Segments S1-S3 remain to be interviewed; the decision below applies the framework's rules to the evidence available now and is to be confirmed with the S1-S3 interviews.

## What was asked and answered

| Framework section | Finding |
|---|---|
| Context | Maintainer and first internal user at once. Wants to apply AI governance in a controlled way, understand agent behaviour deeply, get an automated pipeline that tests and measures agent quality (model and other artefacts together), and eventually agents that build agents. Concern: the whole package breaks if the process is not split into modular phases (design / governance / policy / build / test / release). |
| One real run (e2e, PR #20) | Friction: several hours at the machine per run, unable to let go of the process, commands run by hand. Wanted instead: authorise, give budget and requirements, then review the finished agent or the test results. |
| Pain and incidents | Behaviour tests cost real money on every run; record/replay would help and enable a TDD-style loop. No forgotten manual steps as such, but manual work degrades into atom-level decisions: a declared dev budget (e.g. 5 EUR) should not require approval per API token — run headless with the user's subscription and deterministic programs. |
| Reaction to A | Nothing blocks it; it matches the need. Must stay a modular, shareable package. |
| Reaction to B | Yes — matches the "authorise, budget, requirements, review" vision. At the start, a specific skill for the agent that iterates the need with the human and forces the agent to know the pipeline. |
| Draft model | Planning (stages 1-3) must be possible separately from implementation: save as a draft, iterate, then implement. |
| Constraints | Runs on own server, portable to the cloud as a container. API tokens allowed with permission and a budget; prefer the user's own subscriptions. Secrets never in the repository: a local separate location or a dedicated secret manager. The initial definition of a run environment should be strict and interview-driven, from source documents (org governance, policies, guardrails). |
| Licence | Start in private design; possibly open as a licensed public repository later. |
| Their goals (6 months) | (1) Every PR in `Rahola/edgy-skills` gets a gate result without the maintainer touching the keyboard. (2) A new agent goes from idea to release without the maintainer being tied to the process. Additionally: strictly validated, governance-compliant agents, and an ADR recorded for each agent's decisions and choices. |
| edgy-skills | Start small and grow step by step. |
| Stages 1-3 automation | Iterative human-in-the-loop: interview + source material, then the agent's proposal and plan, refinements with the human, finally approval. The agent asks clarifying questions and raises possible contradictions. Fully headless only later, for stages 4+. |

## Decision per the framework's rules

- **A first.** The first outside user is a team with agent or skill repositories — concretely `Rahola/edgy-skills` (segment S1): a CI gate per pull request, static checks plus behaviour replay at zero marginal model cost. Nothing blocks adoption; packaging as a modular, shareable unit is a requirement (gap 2 in the overview).
- **B is the real product**, built on the run ledger that A and C also need: one `pipeline.yaml`, named approval points, budgets as declared envelopes (deterministic enforcement, no per-call approval), draft specs for stages 1-3, and a skill-runner contract for headless execution. Measured by human hands-on time per run dropping from hours to review-only.
- **C deferred.** The interviewee judged a portal for collecting user inputs architecturally too heavy for now. The revisit trigger stays: several users needing one shared record.

## Goals formulated from the interview (draft for review)

| # | Goal | Baseline today | Target in 6 months | Evidence |
|---|---|---|---|---|
| G1 | Every PR in `Rahola/edgy-skills` gets a gate result (static checks + behaviour replay) with no manual commands | gate run by hand per change | 100% of PRs; feedback under 10 min; marginal model cost per PR = 0 via replay | sections "Pain and incidents", "Reaction to A", "Their goals" |
| G2 | A new agent runs from draft spec to released bundle through one declared pipeline with named approvals, without the maintainer being tied to the process | several hours hands-on per run; hand-kept run log | human involvement = approvals and final review only; 100% of approvals in the run ledger with approver and time | sections "One real run", "Reaction to B", "Their goals" |
| G3 | Every released agent has its decisions recorded as ADRs and passes policy-linked gates | ADRs not recorded systematically; 6 tooling gaps from the e2e run, 2 still open | one ADR per agent decision; gaps 5 and 6 (reserving a call for the final answer, injection through tool results) closed | section "Their goals" |

## Review questions 1-4, answered with this evidence

1. **First outside user:** a team with agent repositories — `Rahola/edgy-skills` first (proposal A).
2. **Skills as first-class subjects:** yes — edgy-skills is the first test target, and stages 1-3 need an interview/design skill that iterates the need with a human and raises contradictions.
3. **Licence:** start private; opening as a licensed public repository later is possible. Distribution: modular package + container image + CI action (A), pipeline file + runner (B).
4. **Stages 1-3:** human-in-the-loop and iterative (draft, refinements, approval); fully headless only for stages 4+. A budget is a declared envelope enforced deterministically, not a per-call approval. Secrets never in the repository.
