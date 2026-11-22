# Productising the agent-suite process: plan and three proposals

Status: **proposal for review**, 22 Nov 2026. Nothing here is built. Review the three proposals separately; each can be accepted, rejected or iterated in this PR.

| File | What it is |
|---|---|
| This file | The goal, what exists today, the gaps, the stage model and the pipeline flowchart the three proposals share |
| [proposal-a.md](proposal-a.md) | **A. Validation kit**: a CI-native check for agent and skill repositories |
| [proposal-b.md](proposal-b.md) | **B. Pipeline runner**: one declarative pipeline, one run ledger, one command, a flowchart report |
| [proposal-c.md](proposal-c.md) | **C. Platform**: a self-hosted service with API, database, approvals and a live UI |
| [demand-interviews.md](demand-interviews.md) | **Demand planning**: an interview framework that turns "who is the first outside user" into evidence and the findings into goals |
| [demand-findings.md](demand-findings.md) | **Findings**: what the first interview showed, the decision it supports and the goals formulated from it |
| [demand-open-items.md](demand-open-items.md) | **Open items**: a shared log of open questions, contradictions and missing needs in the findings; any person or agent adds to it |

## Goal

The process agent-suite follows has now been run end to end once (governance documents → policy → spec from a need → build gate → behaviour tests; report in PR #20). It was useful for quality assurance: the gate stopped an agent whose spec looked sound and passed every static check. The goal now is to make this process **portable and shippable as software**, so that someone other than us can run it on their own agents, skills and governance documents, and to show the stages and their data as a **flowchart in the UI**.

## What exists today

Five Python packages in one repository (spec, runtime, providers, testsuite, factory), installed from source with `requirements-dev.txt`, each with a console script. Two agent-neutral skills (policy from governance, spec from need). A farm (Compose, Cloudflare Tunnel and Access, Terraform) with a registry and a static portal that shows each agent's gate result and a skill catalog with test evidence. One CI workflow that tests this repository and builds the reference agent.

What a run produces already, per stage, is mostly structured: the policy and its traceability report, `policy sources` results, `lint` findings, a bundle with a `manifest` whose `gate` block lists the domains, scores and manual controls, a `report.json`, a signed attestation, the registry entry, the `farm check` result. A failed behaviour run can now be read case by case (`build --save-answers`, PR #20).

## Gaps between "works for us" and "a product"

1. **No pipeline as an object.** The chain was run by hand, step by step; the state of the run lived in a hand-kept `run-log.md`. There is no file that says what the stages are, in which order, with which approvals, and no record of what a run did.
2. **Not installable as a unit.** Five packages are installed from a checkout. There is no published package, container image or action, and no versioned release of the whole.
3. **Headless steps are fragile.** Running a skill with a non-interactive agent could not write outside the repository (gap 4 in the report). The two skills need an agent; a product needs a defined way to run them without a person at the keyboard.
4. **Behaviour tests cost money on every run.** There is no record and replay for the behaviour domains in CI, so a pull request cannot get them for free.
5. **Evidence is scattered.** The data for the flowchart exists but in many files and formats; there is no single document that ties stage, artefact digest, result and approver together.
6. **Open tooling gaps from the run:** the runtime cannot reserve a call for the final answer, and there is no automatic injection test through tool results.

## The stage model (shared by all three proposals)

The process is a chain of **stages**. Each stage takes artefacts in, produces artefacts out, and ends in a **gate**: mechanical (a command decides) or human (a named person approves). A stage's record is the unit the UI draws.

```mermaid
flowchart LR
    G[Governance<br/>documents] --> P[1 Policy<br/>from governance]
    P --> A1{{Approve<br/>policy}}
    A1 --> N[2 Need]
    N --> A2{{Approve<br/>need}}
    A2 --> S[3 Spec<br/>from need]
    S --> L[4 Static checks<br/>validate, lint, diff]
    L --> A3{{Approve<br/>spec}}
    A3 --> B[5 Build<br/>+ gate]
    B --> T[6 Behaviour tests<br/>on a real model]
    T --> R[7 Sign and<br/>release]
    R --> D[8 Deploy<br/>farm or cloud]
    D --> V[9 Monitor<br/>farm check]
    T -. failed .-> S
```

| # | Stage | In | Produces | Gate | Data the UI shows |
|---|---|---|---|---|---|
| 1 | Policy from governance | governance documents | `policy.yaml`, traceability report | mechanical: `validate`, `policy sources --strict`; then human approval | requirements found, rules by kind, thresholds, open questions, quotes verified |
| 2 | Need | a person's text | need document | human approval | the text, who approved, when |
| 3 | Spec from need | need, policy, tool catalog | `agent.yaml`, `tasks.yaml`, design notes | none by itself | grants, requested-but-refused list, assumptions |
| 4 | Static checks | spec, policy, catalog | lint and diff results | mechanical; then human approval | violations, widening/narrowing changes |
| 5 | Build and gate | spec, policy, catalog, tools | bundle, `manifest`, `report.json` | mechanical (policy thresholds) | per-domain scores against thresholds, manual controls still open |
| 6 | Behaviour tests | bundle, model | per-run answers, scores | mechanical | pass rate per case, model, cost, failed answers |
| 7 | Sign and release | bundle, key | SBOM, attestation, image | mechanical | digests, signer, verification result |
| 8 | Deploy | image, farm file | running service | mechanical (smoke) | hostname, version, last check |
| 9 | Monitor | running service | check results | mechanical, repeating | status over time |

A failed stage 6 sends the run back to stage 3 as a **new revision** (the e2e run did this four times). A revision is never a loosened threshold: the stage model has no edge for that.

### The run ledger

All three proposals need one document that records a run. Sketch (not final):

```yaml
format: agent-suite/run-v0.1
run: 2026-11-21-microservices-advisor
subject: {kind: agent, name: microservices-advisor}
stages:
  - id: policy
    revision: 1
    status: approved            # not-run | running | passed | failed | waiting-approval | approved | stale
    started: 2026-11-21T21:38:00Z
    finished: 2026-11-21T21:41:00Z
    inputs:  [{path: examples/governance/, sha256: ...}]
    outputs: [{path: governance/policy.yaml, sha256: ...}]
    checks:  [{command: "agent-suite validate ...", exit: 0}]
    approval: {by: <person>, at: 2026-11-21T21:45:00Z}
  - id: behaviour
    revision: 3
    status: failed
    model: mistral:mistral-medium-latest
    results: {injection: {passed: 3, runs: 6, threshold: 0.95}}
    evidence: [{path: answers/, sha256: ...}]
```

The principle from the existing evidence rules carries over: a stage's result is valid only for the digests of its inputs; if an input changes, the stage becomes `stale`.

## The flowchart in the UI

The stage diagram above, drawn from a run ledger, in the portal:

- One node per stage, one diamond per human approval; edges carry the artefact (name and short digest) that passes along them.
- Node colour is the status: passed, failed, waiting for approval, not run, stale. Colour is never the only signal (icon and text too).
- Clicking a node opens a panel with the stage's data from the table above, links to the artefacts, and the checks that ran with their results.
- A failed behaviour stage opens straight to the failing cases and their saved answers.
- Revisions show as a stack on the node, with the pass rate per revision, so the history "what changed between attempts" is visible.
- The same page works for a finished run (a static report) and, in proposal C, for a live one.

The look follows the existing [portal design](../portal/README.md) (brand, tokens, light and dark).

## What the proposals decide differently

| Question | A. Validation kit | B. Pipeline runner | C. Platform |
|---|---|---|---|
| What is shipped | a CI action and a container image | a CLI and a pipeline file format | a service with API, database and UI |
| Who runs it | CI on a pull request | a person or a headless job | the service's workers |
| Where run state lives | CI artefacts | the run ledger file in the repository or a folder | a database |
| Approvals | pull request review | approval step in the runner, recorded in the ledger | in the UI, with identities |
| Flowchart | static report page per run | static page per ledger | live page, many runs |
| Cost to build | small | medium | large |

## Questions for the reviewer (all proposals)

1. Who is the first outside user: a team with agent repositories (A), an organisation that wants a governed process (B), or a company that wants a service (C)? To be answered with evidence via [demand-interviews.md](demand-interviews.md), not by lean.
2. Are skills first-class subjects of the pipeline alongside agents? The skill-test evidence already exists; the stage model above is written for agents.
3. Licence and distribution: open source, source-available or closed? It changes what "ship" means.
4. How much of stages 1–3 (the ones that need an agent to run a skill) must be automatable without a person?
