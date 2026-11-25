# Demand: open items

Status: **working log**, started 22 Nov 2026. Open questions, contradictions and missing needs found in [demand-findings.md](demand-findings.md) and the [proposals](README.md). The aim is to sharpen the goals before choosing the solution.

## How to add to this log

Any person or agent may add items and answers here, in this PR or later ones.

- Add a new item at the end of its group with the next free number. Never renumber or delete an item; close it instead.
- Each item says what is open, why it matters, and what would close it (a question to someone, a check, a decision).
- Answer under the item: `Answer (who, date):`. When it changes a goal or a decision, edit [demand-findings.md](demand-findings.md) in the same change and set the status to `decided`.
- Statuses: `open`, `answered` (information given, no decision needed), `decided`, `dropped` (with a reason).
- `Raised by` names the person or the agent and its model, so readers can weigh the source.
- No secrets, customer names or customer material here: anonymise as in the interview rules.

## Evidence and method

**OI-1. The decision "A first" rests on one S0 interview.** Status: decided. Raised by: Claude (Opus 5.5).
The framework's own rule is "A first if at least 5 of S1 name the pain". `Rahola/edgy-skills` is the maintainer's own repository, so it is S0 again, not a first outside user. A-first may still be right, but as a working assumption, not as evidence.
Closes by: relabel the decision as "working assumption (S0 only)" and name 2-3 concrete S1 candidates to interview.
Answer (Roope, 22 Nov 2026): The maintainer is the only user for now, so his interviews are the only source. Other segments are interviewed when there are people to ask. The decision rules are relaxed for this phase (see [demand-interviews.md](demand-interviews.md#current-phase-one-maintainer)); decisions are based on S0 and say so.

**OI-2. Interview bias.** Status: answered. Raised by: Claude (Opus 5.5).
The interviewee also wrote the proposals and was shown them (step 4). That is fine for S0. For S1-S3, ask about pains (steps 1-3) before showing any proposal, and do not let the proposals' author run the interview alone.
Closes by: a note in [demand-interviews.md](demand-interviews.md) on interviewer and order.
Answer (Claude, 22 Nov 2026): accepted as a known limit of the one-maintainer phase (OI-1). The order rule (pains before proposals) stays in the framework for later S1-S3 interviews.

## Goals

**OI-3. G1 "marginal cost 0" contradicts the evidence rule.** Status: decided. Raised by: Claude (Opus 5.5).
Replay fails when the tested artefact changes (proposal A), and the portal shows a skill as passed only after a real agent-suite run ([portal design](../portal/README.md#what-passed-means)). A pull request that changes a `SKILL.md` therefore needs a live run, which costs money or subscription quota.
Closes by: a decision on what gate a PR that changes a skill gets (static checks plus a live run within a budget, or static checks plus a visible "evidence stale" result), and G1's target rewritten to match. For example: zero model cost for PRs that do not change a tested artefact; within budget X for those that do.
Answer (Roope, 22 Nov 2026): Costs are allowed. Replay is used where it is recognised as sufficient; a change to the tested artefact gets a live run. This was the intent. G1 in [demand-findings.md](demand-findings.md) is rewritten to match; the rule for "sufficient" is open as OI-17.

**OI-4. Skill testing does not exist yet, and G1's baseline is unclear.** Status: open (premise corrected). Raised by: Claude (Opus 5.5).
G1 depends on the [skill quality testing](../../use-cases.md#testing-the-quality-of-a-skill-collection) use case, which is planned, not built. The baseline "gate run by hand per change" does not match edgy-skills today: it has its own checks (`tools/check.sh`: validator, registry sync, example references, privacy scan) in its own CI.
Closes by: stating what agent-suite adds on top of `check.sh` (triggering, tasks on models, injection and spoof), and a baseline that names today's checks.
Correction (Claude, 22 Nov 2026): the premise was wrong. Skill testing exists (`agent-suite skill-test`, and `agent-factory skills` for the catalog page with recorded results); the item was written from an older branch. What stays open is G1's baseline and what agent-suite adds on top of `check.sh`.

**OI-5. A private agent-suite and a public edgy-skills.** Status: decided. Raised by: Claude (Opus 5.5).
`Rahola/agent-suite` is private, and `Rahola/edgy-skills` is public. As far as known, a workflow in a public repository cannot use an action from a private repository, and a private container image needs registry credentials in the public repository's CI. "Start private" (licence finding) therefore collides with G1.
Closes by: checking GitHub's current rules, then a decision: publish only the CI kit (package or image), run the gate on our own runner triggered from the public repository, or open the kit before the rest.
Answer (Roope, 22 Nov 2026): agent-suite stays private while it takes shape. Until then it is bound to and tested with a local checkout of edgy-skills on the maintainer's machine, not with the public repository's CI. Later it is opened as a public, licensed repository; the PR gate in `Rahola/edgy-skills` comes then. G1 is split into these two phases.
Answer (Roope, 22 Nov 2026, later): not public for now, with no date. How the CI part is shared with others is decided later.

**OI-6. Where G1's gate runs.** Status: answered. Raised by: Claude (Opus 5.5).
The constraints say "own server, portable to the cloud". A GitHub-hosted runner with subscription or API credentials puts a secret outside our control. A self-hosted runner on a public repository runs code from outside pull requests.
Closes by: choosing the runner, and a rule for pull requests from forks (for example: static checks only, live runs only after a maintainer's label).
Answer (Claude, 22 Nov 2026), from the OI-5 decision: in the private phase the gate runs locally on the maintainer's machine. The runner and the fork rule are decided when the repository is opened.

**OI-7. Subscriptions in headless automation.** Status: answered. Raised by: Claude (Opus 5.5).
The findings prefer the user's own subscriptions over API tokens. Check that the terms of each subscription (Claude, Mistral) allow non-interactive, automated use from CI before building on it. If they do not, the budget has to be API keys.
Closes by: checking the current terms per provider and recording the result with its date.
Answer (Roope, 22 Nov 2026): the maintainer has run both headless himself (Claude Code in print mode, `claude -p`, and Mistral directly) and sees no problem for his own use. Note (Claude): this is the maintainer's own use on his own machine. The terms were not re-checked; check them again before the pipeline runs on someone else's behalf or in shared CI.

**OI-8. The budget envelope is undefined.** Status: decided. Raised by: Claude (Opus 5.5).
"Declared envelope, enforced deterministically" is a good principle, but it is not yet specified.
Closes by: answering four questions. What is the unit (EUR per run, per PR or per month)? Who sets it? What happens when it runs out (stop and report, or a cheaper model)? How is subscription use counted when it has no EUR metering?
Answer (Roope, 22 Nov 2026):
- **When the budget runs out**, the run stops with an error and an explanation of what ran out and where. The person can then raise the budget, check the credits of the API subscription behind the key, or stop the run there.
- **Two limits.** If planning decides to use paid API keys, the person is asked to confirm the available budget and the hard limits before the run. The outer limit is the provider's own hard cap (for example, a 10 EUR maximum set in Mistral's console for that key). The pipeline's budget is the inner limit and stops first.
- **Subscriptions** (Claude Code headless, a Mistral subscription) are not counted in EUR; their own quotas are the limit.

**OI-9. G2 has no measurable baseline.** Status: answered. Raised by: Claude (Opus 5.5).
"Several hours hands-on per run" is not a number, so the target "approvals and final review only" cannot be shown to be met.
Closes by: recording hands-on minutes per stage in the run log of the next run, and a numeric target (for example, at most N minutes per release besides approvals).
Answer (Roope, 22 Nov 2026): the end-to-end run took about five hours of active work at the machine (from 21:00 to 02:00), following the run and pair-programming with Claude the whole time. This is G2's baseline. A numeric target is still to be set; proposal (Claude): at most 30 minutes of hands-on time per run besides approvals and the final review, measured from the run ledger.

**OI-10. G3 "one ADR per agent decision" is vague.** Status: open. Raised by: Claude (Opus 5.5).
Closes by: answering three questions. Which decisions need an ADR (model choice, granted tools, a refused request, an accepted risk)? Who writes it (the agent proposes, a person approves)? Where does it live (with the agent, or in `docs/adr/`)?

## Needs missing from the findings

**OI-11. The consumer segment is missing.** Status: decided. Raised by: Claude (Opus 5.5).
The [portal design](../portal/README.md) (PR #14) is for consumers: people who install skills, and later call headless agents and deterministic tools over MCP. The framework has no such segment. The findings defer C as "a portal for collecting user inputs", which is a different thing from a static consumer catalog generated from the registry.
Closes by: deciding whether consumers are a segment (S4) and whether the consumer catalog is in or out of scope for the 6 months.
Answer (Roope, 22 Nov 2026): Out of scope for now. The priority is the pipeline from need to production (B) and the CI tools (A). The portal would be nice to show, but it would quickly become scope creep. The [portal design](../portal/README.md) stays as a later direction.

**OI-12. A demo for customers is a stated motivation with no goal.** Status: answered. Raised by: Claude (Opus 5.5).
The maintainer has said the suite should also work as a demonstration in AI governance work with customers. If that is a goal, it needs a measure: for example, the planned "portfolio demo end to end" with public material, ready by a date. It also needs a confidentiality rule: no customer names or material in this repository (edgy-skills' privacy scan is a model).
Closes by: a G4 or an explicit non-goal.
Answer (Claude, 22 Nov 2026), from the OI-11 decision: no separate goal for now. What can be shown comes from A and B themselves (the flowchart report per run). Revisit if a demo gets a date.

**OI-13. Stated wishes with no goal or non-goal.** Status: open. Raised by: Claude (Opus 5.5).
"Agents that build agents" and "understand agent behaviour deeply" appear in the context, but not in G1-G3.
Closes by: marking each as a later goal, a non-goal for 6 months, or a measure, so the 6-month scope is explicit.

**OI-14. The modularity concern has no requirement.** Status: decided. Raised by: Claude (Opus 5.5).
"The whole package breaks if the process is not split into modular phases" is the interviewee's main worry, but no goal tests it.
Closes by: a non-functional requirement, for example: each stage can be run alone with file inputs and outputs, and the run ledger is the only coupling between stages.
Answer (Roope, 22 Nov 2026): at least these must be separable: **demand, plan, build, run**. Planning is one whole, building another, and when the built agent is approved, release is a part of its own. The nine stages can be evaluated against these; finer modularity only where it can be justified.

Mapping (proposed by Claude, confirmed by Roope 22 Nov 2026):

| Module | Stages | Ends with |
|---|---|---|
| Demand | 1 Policy from governance (per organisation, reused), 2 Need | approved need |
| Plan | 3 Spec from need, 4 Static checks | approved spec |
| Build | 5 Build and gate, 6 Behaviour tests | approved agent |
| Run | 7 Sign and release, 8 Deploy, 9 Monitor | running, monitored agent |

The requirement: each module can be run on its own from files, and the run ledger is the only thing that ties them together. B's first slice (stages 4-6) crosses the plan/build boundary on purpose, which tests that coupling early.

**OI-15. The interview skill for stages 1-3.** Status: open. Raised by: Claude (Opus 5.5).
The findings ask for a skill that iterates the need with a person, knows the pipeline and raises contradictions. `agent-spec-from-need` and `policy-from-governance` exist.
Closes by: deciding whether this is a new skill (for example, need intake before the spec) or an extension of `agent-spec-from-need`, and what it writes: a draft need with open questions, in the ledger.

## Consistency

**OI-16. The end-to-end run is cited as two different PRs.** Status: decided. Raised by: Claude (Opus 5.5).
[README.md](README.md) cited PR #17, which was closed without merging. The findings and the interview framework cite PR #20 (merged) and `docs/demo/end-to-end.md`.
Answer (Claude, 22 Nov 2026): README now cites PR #20. The report file is on the branch #20 merged into, not on this PR's base yet.

## Added after the answers

**OI-17. When is replay sufficient?** Status: decided. Raised by: Claude (Opus 5.5).
OI-3 decided that replay is used where it is recognised as sufficient. That needs a rule a command can apply, not a judgement per run.
Closes by: a rule, for example: replay is sufficient when the digests of the tested artefact (`SKILL.md` and its files, or the spec), the policy and the test cases are unchanged, and the recording's model is still the one the gate names. Anything else gets a live run within the budget (OI-8).
Answer (Roope, 22 Nov 2026): the proposed rule is the starting point and is kept. Otherwise a live run may use the agreed budget when it is needed. No expiry for recordings for now.

**OI-18. Binding to a local edgy-skills checkout.** Status: open. Raised by: Claude (Opus 5.5).
In the private phase (OI-5), agent-suite is tested against a local edgy-skills checkout. The skill-testing use case already says agent-suite must not depend on the repository under test.
Closes by: deciding how the path is given (an argument, or an environment variable such as `EDGY_SKILLS_PATH`) and keeping machine paths out of the repository, as with `~/runtimes/<name>`.

**OI-19. Order: the build pipeline first, then the test part?** Status: decided. Raised by: Roope.
The maintainer is considering starting from the agent build pipeline (B), adding the test part to it after that, and deciding later how the CI part is shared with others. This would reverse "A first" in [demand-findings.md](demand-findings.md).
Claude (Opus 5.5), 22 Nov 2026: in favour, with one distinction. The pipeline cannot run without its gate: stages 5-6 (build gate, behaviour tests, OI-17's replay rule) belong in B's first slice. What comes after is skill testing for edgy-skills and the CI packaging. Reasons: the biggest pain is hours of hands-on work per run (G2), the run ledger is the base both need, and A's main value (a PR gate for others) waits anyway while the repository is private. A first slice of B could be stages 4-6 run from one `pipeline.yaml` that writes the ledger, on the existing end-to-end example. Risk: B is larger than A.
Closes by: the maintainer's confirmation, then the decision and goal order in the findings updated (G2 before G1).
Answer (Roope, 22 Nov 2026): confirmed. Start from the agent build pipeline and its definition, with the gate and behaviour tests in its first slice. What motivates: automated, higher-quality agents with defined policies, following governance, with a careful testing pipeline. Findings updated.

**OI-20. Deployment platforms: how platform-agnostic, and how much do we build ourselves?** Status: decided. Raised by: Roope.
Is the pipeline too self-contained? Should the deployment stage include a survey of the platforms to support, for example moving an agent to Google's agent platform, or is the project already committing to a fully platform-agnostic, partly self-built implementation? The maintainer sees this as the question that needs the most thought.

Claude (Opus 5.5), 22 Nov 2026, input for the decision:

- **What exists.** Stage 8 is already behind target adapters (Compose, farm, Cloud Run; Kubernetes and Azure Container Apps planned). [factory/README.md](../../../factory/README.md) assumes that managed agent platforms "run the agent loop themselves and expect the agent in their own format", and says to check each platform's current offering before building an adapter.
- **That assumption looks partly outdated** (to be checked per platform). The big three managed agent runtimes now also host your own code as a container: Amazon Bedrock AgentCore Runtime (container or direct code, any framework), Microsoft Foundry hosted agents (your own code as a container image, in preview) and Google's agent runtime (Gemini Enterprise Agent Platform, formerly Vertex AI Agent Engine). If so, our image, with its enforcement layer, could run on them and use their identity, gateway, observability and scaling. Each platform has its own invocation contract, so each needs a thin adapter.
- **A suggested principle: own the evidence, rent the infrastructure.** Platform-neutral and ours: the spec, the policy, the gates, the test evidence, the attestation, the run ledger. That is what makes agent-suite worth having. Rented per platform: hosting, identity, gateway, observability, memory. These are commodities, and the [agent portal idea](../../ideas/agent-portal.md) already declines to build the gateway.
- **Two kinds of target, with different costs.**
  1. *Our runtime as a container on a managed agent runtime.* Cheap. Enforcement stays ours (ADR 0002: assume the model is compromised).
  2. *A platform-native agent generated from the spec* (for example Google ADK). Expensive. Enforcement moves to the platform's own controls. It can still be tested from the outside (UC5), but the gate evidence must then say who enforces the limits.
- **Timing.** The survey does not block B's first slice (stages 4-6). It belongs before the second cloud target: a short study with criteria (custom-container support, invocation contract, identity, data residency, where enforcement happens, cost, lock-in) and a list of which platforms customers are likely to use.

Closes by: deciding whether to (a) write the platform survey as an idea document now, or after B's first slice, and (b) accept "own the evidence, rent the infrastructure" as an ADR.

Answer (Roope, 22 Nov 2026): the policy below is adopted.

1. **The unit is a generic OCI image.** The agent is built as one image that can run on any container platform. The image and its evidence are ours; hosting, identity, gateway and observability are rented per platform.
2. **A protocol shim is selected with an environment variable.** The runtime supports several platforms' invocation contracts (routes, health check, port, auth headers), and an environment variable selects one. The image and its signed digest stay the same, so the tested image is the image that runs. Shims are added one at a time, when a platform is needed.
3. **A derived image only when a platform requires one.** If a platform needs its own SDK or base image, a derived image is built `FROM` the generic one, and the attestation covers the chain (generic image → shim → derived image).
4. **Platform-specific settings live in the deployment, not in the image.** This covers the model's route, the tool services' addresses and network, secrets and identity.
5. **Tests run again on a new platform.** On every new target environment, the smoke test and the behaviour tests run there before the agent is approved. A changed model or model route invalidates earlier evidence (as in OI-17).

Still open: when to write the platform survey (it does not block B's first slice), and recording this policy as an ADR when stage 8 is built.
