# Demand findings: first interview with the repository owner

Status: **findings**, recorded with the [interview framework](demand-interviews.md). Interviews with the maintainer (segment S0) are the only source in the current phase: there are no other users yet. Decisions below rest on S0 and say so; other segments are interviewed when there are people to ask. Open questions and their answers: [demand-open-items.md](demand-open-items.md).

## Purpose, in the maintainer's words (22 Nov 2026)

To go from a need to a product decisively, efficiently and in a controlled way, accounting for information security, governance, risks and risk management. The evidence that this was done is the valuable part. The goals below serve this purpose.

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

- **A after B** (S0 evidence; order decided in [OI-19](demand-open-items.md)). The first subject is the maintainer's own skill collection, `edgy-skills`: static checks plus behaviour tests, replay where it is sufficient and a live run otherwise; costs are allowed within a budget. While agent-suite is private it runs against a local edgy-skills checkout; the pull request gate in the public repository comes when agent-suite is opened as a licensed public repository. Packaging as a modular, shareable unit is a requirement (gap 2 in the overview).
- **B first, and the real product** ([OI-19](demand-open-items.md)). The first slice is stages 4-6 (static checks, build gate, behaviour tests with the replay rule of OI-17), run from one `pipeline.yaml` that writes the run ledger, on the existing end-to-end example. It is built on the run ledger that A and C also need: one `pipeline.yaml`, named approval points, budgets as declared envelopes (deterministic enforcement, no per-call approval), draft specs for stages 1-3, and a skill-runner contract for headless execution. Measured by human hands-on time per run dropping from hours to review-only.
- **C deferred, and the consumer portal out of scope.** The interviewee judged a portal for collecting user inputs architecturally too heavy for now, and the consumer catalog ([portal design](../portal/README.md)) would be scope creep. The priority is the pipeline from need to production (B) and the CI tools (A). The revisit trigger stays: several users needing one shared record.

## Goals formulated from the interview (draft for review)

Order: G2 first, with G3 alongside it; then G1 phase 1. The numbers are kept so that references stay valid.

| # | Goal | Baseline today | Target in 6 months | Evidence |
|---|---|---|---|---|
| G1 | Every change to an edgy-skills skill gets a gate result with no manual steps: static checks, replay where sufficient, a live run when the tested artefact changed | edgy-skills' own checks (`tools/check.sh`) in its CI; no agent-suite gate for skills | Phase 1 (private): one command against a local checkout covers 100% of changes. Phase 2 (public): 100% of PRs in `Rahola/edgy-skills`. Feedback under 10 min; model cost only for live runs, within the budget | sections "Pain and incidents", "Reaction to A", "Their goals"; [OI-3, OI-5](demand-open-items.md) |
| G2 | A new agent runs from draft spec to released bundle through one declared pipeline with named approvals, without the maintainer being tied to the process | about 5 hours of active work at the machine per run ([OI-9](demand-open-items.md)); hand-kept run log | human involvement = approvals and final review only (proposed: at most 30 min hands-on besides them); 100% of approvals in the run ledger with approver and time | sections "One real run", "Reaction to B", "Their goals" |
| G3 | Every released agent has its decisions recorded as ADRs and passes policy-linked gates | ADRs not recorded systematically; 6 tooling gaps from the e2e run, 2 still open | one ADR per agent decision; gaps 5 and 6 (reserving a call for the final answer, injection through tool results) closed | section "Their goals" |

## Scope for the 6 months

| In | Out (for now) |
|---|---|
| B first: the pipeline from need to production, with approvals, budgets and the run ledger | The consumer portal and catalog ([portal design](../portal/README.md)) |
| A after B: the CI tools (validation kit), locally against edgy-skills | C: the platform |
| The flowchart report per run, as part of A and B | A separate customer demo |

## Review questions 1-4, answered with this evidence

1. **First outside user:** none yet. The first subject is the maintainer's own `edgy-skills` (proposal A), locally while agent-suite is private.
2. **Skills as first-class subjects:** yes — edgy-skills is the first test target, and stages 1-3 need an interview/design skill that iterates the need with a human and raises contradictions.
3. **Licence:** private while it takes shape, then opened as a licensed public repository. Distribution: modular package + container image + CI action (A), pipeline file + runner (B).
4. **Stages 1-3:** human-in-the-loop and iterative (draft, refinements, approval); fully headless only for stages 4+. A budget is a declared envelope enforced deterministically, not a per-call approval. Secrets never in the repository.
