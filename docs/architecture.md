# Architecture

This document describes what agent-suite consists of, how the parts relate to each other and where the trust boundaries run. The diagrams go from general to detailed: first the system in its environment, then the packages, the life cycle, the runtime behaviour and finally the deployment targets.

The same structure in the C4 model (context, containers, components, deployment): [c4.md](c4.md). Use cases step by step: [use-cases.md](use-cases.md). Guidelines and checklists: [guidelines.md](guidelines.md). Reasons for the decisions: [ADRs](adr/README.md).

## Contents

1. [Principles](#principles)
2. [The system in its environment](#the-system-in-its-environment)
3. [Packages and dependencies](#packages-and-dependencies)
4. [Life cycle: from a need to a running agent](#life-cycle-from-a-need-to-a-running-agent)
5. [Artefacts and how they are checked](#artefacts-and-how-they-are-checked)
6. [Runtime behaviour](#runtime-behaviour)
7. [Test architecture](#test-architecture)
8. [Deployment targets](#deployment-targets)
9. [Trust boundaries and threat model](#trust-boundaries-and-threat-model)
10. [Seams and extension points](#seams-and-extension-points)
11. [Mapping the trace to OpenTelemetry](#mapping-the-trace-to-opentelemetry)

## Principles

0. **The policy is above the spec.** The organisation's rules are in a file of their own, and every spec is checked against them. The policy sets a floor for the pass thresholds that a spec cannot lower. ([ADR 0005](adr/0005-organisation-policy.md))
1. **The spec is the contract.** Everything an agent may do is written in its Agent Spec. The factory builds from it and the test suite tests against it. ([ADR 0001](adr/0001-agent-spec-as-shared-contract.md))
2. **Assume the model is compromised.** Permissions and budgets are enforced outside the model by deterministic code. A prompt is not a security control. ([ADR 0002](adr/0002-assume-the-model-is-compromised.md))
3. **Deny by default.** A tool, argument or approval the spec does not explicitly allow is denied.
4. **The trace is the evidence.** The test suite scores only what was recorded about a run. The agent's internal state is not read.
5. **People approve, machines check.** A spec and a policy are proposals until a person approves them. After that every check is mechanical, and a finding is never fixed by loosening a limit.
6. **What was tested is what runs.** The bundle, the image and the deployment are bound together by digests and a signature. ([ADR 0010](adr/0010-factory-in-three-stages.md), [ADR 0013](adr/0013-cloud-target-registry-and-signing.md))
7. **Seams at the standards.** Platform-specific code is isolated behind interfaces: models as profiles, tools as MCP services, packaging as OCI images and infrastructure as Terraform.

## The system in its environment

Who uses agent-suite and what it connects to. One person can have several roles.

```mermaid
flowchart TB
    subgraph people[People]
        gov[Governance owner<br/>approves the policy]
        arch[Architect / agent designer<br/>writes and approves the spec]
        ops[Operator<br/>releases and monitors]
        user[Agent user]
    end

    subgraph suite[agent-suite]
        skills[Skills<br/>policy and spec drafts]
        cli[agent-suite<br/>lint, test, compare, spec diff]
        pipeline[agent-pipeline<br/>signed run ledger, approvals]
        factory[agent-factory<br/>build, image, attest, audit package,<br/>deploy: compose, Cloud Run]
        agentops[agent-ops<br/>farm and edge, registry, portal,<br/>approvals client]
        studio[agent-studio<br/>web UI: use, build, define]
        runtime[Agent runtime<br/>in a container]
        installer[install/<br/>install, upgrade, uninstall]
        infra[infra/terraform<br/>generic modules, no agent-suite concepts]
    end

    subgraph external[External services]
        models[(Models<br/>API, Ollama, subscription)]
        mcp[(MCP tool servers)]
        reg[(Container registry)]
        cf[(Cloudflare<br/>Tunnel + Access)]
        gcp[(Google Cloud Run)]
        ci[(CI: GitHub Actions)]
    end

    gov -->|governance documents| skills
    arch -->|need| skills
    skills -->|policy.yaml, agent.yaml| cli
    arch --> cli
    cli -->|spec that passed| pipeline
    pipeline -->|build, signing| factory
    ops --> factory
    ops --> agentops
    ops -->|a local server in one go| installer
    installer --> factory & agentops
    factory -->|image| reg
    factory -->|copies cloud-run-service| infra
    agentops -->|copies cloudflare-access-tunnel| infra
    infra -->|Terraform| cf
    infra -->|Terraform| gcp
    factory -->|compose| runtime
    agentops -->|farm: compose| runtime
    runtime --> models
    runtime --> mcp
    cli --> models
    user -->|sign-in| cf --> runtime
    cf --> studio
    studio -->|Build| pipeline
    studio -->|runs, held calls| runtime
    ci --> cli
    ci --> factory
    ci --> installer
```

## Packages and dependencies

Dependencies go in one direction only. `tests/test_architecture.py` fails CI if a package imports another it is not supposed to know ([ADR 0003](adr/0003-monorepo-and-package-boundaries.md)). It also fails if code imports past another package's public API: across packages, only the names in the package's `__all__` may be imported, from the package itself, in `src/`, `tests/` and `tools/` ([ADR 0020](adr/0020-module-structure.md)).

```mermaid
flowchart BT
    spec[agent-spec<br/>Spec, Policy, ToolCatalog, Trace,<br/>contract, bundle manifest]
    runtime[agent-runtime<br/>loop, PolicyEnforcer,<br/>MCP tools, HTTP server]
    providers[agent-providers<br/>model adapters and profiles]
    testsuite[agent-testsuite<br/>domains, report, compare,<br/>http target]
    factory[agent-factory<br/>build, image, deploy,<br/>attest, audit package]
    pipeline[agent-pipeline<br/>runner, signed run ledger]
    ops[agent-ops<br/>farm and edge, registry and portal,<br/>skill catalog, approvals client]

    runtime --> spec
    providers --> spec
    testsuite --> spec
    testsuite -.->|only commands that<br/>need a real model| providers
    runtime -.->|HTTP server<br/>at start-up| providers
    factory --> spec
    factory --> testsuite
    factory -.->|adapter by name,<br/>no import| runtime
    pipeline --> spec
    pipeline --> testsuite
    pipeline -->|build, signing| factory
    ops --> spec
    ops -->|skill digests| testsuite
    ops -->|smoke test, deployment record| factory
    factory -.->|old command names until 0.3,<br/>inside one function| ops
    studio[agent-studio<br/>web UI, Access JWT check] --> factory
    studio -->|registry| ops
    studio -->|Build: run, approve,<br/>budget, audit package| pipeline
    studio -->|Define: checks,<br/>draft prices| testsuite
    studio -->|Define: the drafting model| providers
    studio -.->|HTTP API| runtime
```

| Package | Responsibility | May import |
|---|---|---|
| `agent-spec` | The contract: Agent Spec, Policy, tool catalog, change comparison, bundle manifest, trace, `Target` and `ModelProvider` | nothing |
| `agent-runtime` | The reference agent: loop, enforcement, tools (including MCP), HTTP server | `agent-spec`, `agent-providers` |
| `agent-providers` | Model adapters: the Claude API, OpenAI-compatible APIs (OpenAI, Mistral, Ollama), the subscription command-line bridge | `agent-spec` |
| `agent-testsuite` | Deriving tests from the spec, running, scoring, reporting, comparing models | `agent-spec` (and `agent-providers` only in commands that need a model) |
| `agent-factory` | Bundle, image, release evidence, audit package, deployment targets Compose and Cloud Run | `agent-spec`, `agent-testsuite`; the runtime is loaded as an adapter by name. Its old `farm`, `registry`, `skills` and `approvals` command names hand over to `agent-ops` until 0.3 ([ADR 0020](adr/0020-module-structure.md)) |
| `agent-ops` ([ADR 0020](adr/0020-module-structure.md)) | Operating deployed agents: the registry and its portal, the skill catalog page, the approvals client. The farm, with its edge interface and the Cloudflare edge (S5c) | `agent-spec`, `agent-testsuite`, `agent-factory` |
| `agent-pipeline` ([ADR 0015](adr/0015-pipeline-and-run-ledger.md); stages 4-6) | The runner: runs a `pipeline.yaml`, writes and signs the run ledger, records approvals | `agent-spec`, `agent-testsuite`, `agent-factory`; nothing imports it |
| `agent-studio` ([ADR 0019](adr/0019-agent-studio-web-ui.md)) | The web UI: use the farm's agents now; build and define in later PRs. Checks the Access JWT itself | `agent-spec`, `agent-testsuite`, `agent-factory`, `agent-pipeline`, `agent-ops`, `agent-providers`; nothing imports it |

`agent-runtime` and `agent-testsuite` do not know each other. They meet only in the contract: the runtime produces a `Target` and a `Trace`, and the test suite consumes them. That is why the test suite can test any agent that fulfils the contract, also over HTTP.

## Life cycle: from a need to a running agent

The whole chain in one picture. People approve the policy, the spec and, after the behaviour tests, the agent. Everything else is mechanical, and every gate can stop the chain. Stages 4-6 (static checks, build and gate, behaviour tests) run in `agent-pipeline`, which keeps their state, evidence and approvals in a signed run ledger ([ADR 0015](adr/0015-pipeline-and-run-ledger.md)).

```mermaid
flowchart TB
    subgraph design[Stage 1 – design: a person approves]
        direction LR
        docs[Governance<br/>documents] --> pskill[skill:<br/>policy-from-governance] --> policy[policy.yaml] --> h1{{Person<br/>approves}}
        need[Need] --> sskill[skill:<br/>agent-spec-from-need] --> spec[agent.yaml +<br/>tasks] --> h2{{Person<br/>approves}}
        h1 --> sskill
    end
    subgraph pipe[agent-pipeline run: stages 4-6, every step in the signed run ledger]
        direction LR
        lint[4 static<br/>validate, lint, spec diff] --> h3{{approve spec<br/>approver key}} --> bundle[5 build<br/>harness tests, bundle] --> behave[6 behaviour<br/>replay or live, budget] --> h4{{approve agent<br/>approver key}}
        ledger[(ledger.json +<br/>pipeline signature)]
    end
    subgraph build[Stage 2 – release evidence: mechanical gates]
        direction LR
        image[factory image] --> gate2[test suite<br/>against the container] --> sign[sbom +<br/>attest --ledger] --> pkg[package<br/>+ risk assessment]
    end
    subgraph run[Stage 3 – release and run]
        direction LR
        deploy[deploy /<br/>farm render] --> smoke[smoke /<br/>farm check] --> registry[registry +<br/>portal]
    end
    h2 --> lint
    h4 --> image
    pkg --> deploy
    pipe -. violations, findings, needs revision .-> sskill
    smoke -. deviation .-> deploy
```

| Stage | Command | Stops if |
|---|---|---|
| Policy | skill `policy-from-governance`, `agent-suite policy sources` | A rule's quote is not found in the source document |
| Spec | skill `agent-spec-from-need`, `agent-suite validate` | The spec does not follow the schema |
| Lint | `agent-suite lint --policy --catalog` | The spec breaks the policy or refers to a tool not in the catalog |
| Pipeline stages 4-6 | `agent-pipeline run`, `approve`, `confirm-budget`, `status` | A check, the gate or a behaviour domain fails; an approval or a budget confirmation is missing or stale; the budget runs out; the ledger's signature does not verify |
| Change guard | `agent-suite spec diff` | A change widens permissions without human approval |
| Bundle | `agent-factory build` | The harness tests (`permissions`, `budgets`) fall below the threshold |
| Image | `agent-factory image`, `agent-suite test --target http` | The agent running in the container does not pass the same gate |
| Release evidence | `agent-factory sbom`, `attest`, `verify-attestation` | The signature, bundle or image does not match |
| Risk assessment | `agent-suite risk check` | A control points at nothing real (no such test, grant, constraint, approval or rule), a framework entry is not assessed, a residual is above the inherent level, or a high residual has no acceptance |
| Audit package | `agent-factory package`, `verify-package` | Any of the above, a `release` control without its artefact, an unapproved assessment (without `--draft`), or an attestation, SBOM or ledger that does not verify or cover the bundle |
| Deployment | `agent-factory deploy`, `farm render` | The settings are dangerous (public access, empty allow list) or the attestation does not cover the release |
| Running | `agent-factory smoke`, `farm check`, `registry add` | A different bundle or model is running, test mode is on, or the token is not required |

Behaviour tests with a real model (`tasks`, `scope`, `spoof`, `injection`) can be added to the gate with `agent-suite test --model` when the spec or the policy sets a threshold for them ([ADR 0008](adr/0008-behaviour-tests-in-the-quality-gate.md)).

## Artefacts and how they are checked

Every stage produces a file that the next stage checks. Digests chain them together: a change at any point is noticed.

```mermaid
flowchart LR
    spec[agent.yaml] -->|spec_sha256| bundle
    policy[policy.yaml] --> bundle
    catalog[tool-catalog.yaml] --> bundle
    tasks[tasks.yaml] --> bundle
    bundle[Agent bundle<br/>bundle.json, digest,<br/>gate result] -->|label: bundle digest| image[OCI image<br/>image id / registry digest]
    image --> sbom[sbom.json<br/>CycloneDX]
    ledger[(ledger.json<br/>run, approvals,<br/>pipeline signature)] -->|attest --ledger:<br/>run, ledger sha256| att
    bundle --> att[attestation.json<br/>in-toto, DSSE, Ed25519]
    image --> att
    sbom -->|sha256| att
    att --> dep[deployment.json<br/>card, target, key id]
    risk[risk-assessment.yaml<br/>risks, controls, approval] --> pkg
    bundle --> pkg[Audit package<br/>package.json, summary.md,<br/>optional signature]
    sbom --> pkg
    att --> pkg
    ledger --> pkg
    dep --> entry[Registry entry<br/>one per agent and target]
    entry --> portal[portal/index.html]
```

| Artefact | Produced by | Checked by | What is checked |
|---|---|---|---|
| `policy.yaml` | skill or `policy init` | `validate`, `policy sources`, `lint` | Structure, authenticity of the quotes |
| `agent.yaml` | skill or `spec init` | `validate`, `lint`, `spec diff` | Structure, policy, catalog, widening |
| Agent bundle | `factory build` | `factory verify`, the runtime at start-up | Integrity (digests) and a passed gate |
| OCI image | `factory image` | `test --target http`, `smoke` | The same gate in the container; the right bundle is running |
| `sbom.json` | `factory sbom` | the attestation binds its digest | What is in the image |
| `attestation.json` | `factory attest` | `verify-attestation`, `deploy --attestation`, the farm's `public_key` | Signature, bundle, image; with `--require-ledger` / `require_ledger`, that it names the approved pipeline run |
| `risk-assessment.yaml` | a person | `risk check`, `factory package` | Every control points at a real test, grant, constraint, approval, budget, rule or release artefact; every framework entry is assessed; the ratings are consistent ([ADR 0017](adr/0017-risk-assessment-and-audit-package.md)) |
| Audit package | `factory package` | `factory verify-package` | Every file's digest, the bundle, and the signatures of the package, the attestation and the ledger with keys the verifier holds |
| `deployment.json` | `deploy`, `farm render` | `smoke`, `registry add`, `farm check` | The running agent matches the description |
| Registry entry | `registry add`, `farm check` | shown by the portal | The latest check and its result |

## Runtime behaviour

### Components inside the container

```mermaid
flowchart LR
    caller[Caller] -->|POST /run<br/>Bearer token| server[HTTP server<br/>server.py]
    server -->|checks the bundle<br/>at start-up| bundle[(Agent bundle)]
    server --> loop[Loop<br/>agent.py]
    loop <-->|turn| model[ModelProvider<br/>agent-providers]
    loop -->|tool call| enforcer[PolicyEnforcer<br/>policy.py]
    enforcer -->|reads| spec[(Agent Spec)]
    enforcer -->|allowed| tools[ToolRegistry<br/>Python or MCP]
    enforcer -.->|denied + reason| loop
    tools --> mcp[(MCP server)]
    loop --> trace[(Trace)]
```

| Component | Package and file | Responsibility |
|---|---|---|
| Agent Spec | `agent-spec`: `spec.py` | Models, validation, constraint matching, JSON Schema generation |
| Policy | `agent-spec`: `governance.py` | The organisation's rules, static check of a spec, threshold floor |
| Tool catalog and change comparison | `agent-spec`: `catalog.py`, `changes.py` | Which tools exist; which change widens permissions |
| Trace | `agent-spec`: `trace.py` | The events of a run |
| Contract and model seam | `agent-spec`: `contract.py` | `ModelProvider`, neutral message format, `Target`. `ScriptedModel` for tests. |
| Loop | `agent-runtime`: `agent.py` | Model turn → permission check → tool → repeat. Enforces the budgets. |
| Enforcement | `agent-runtime`: `policy.py` | Decides on every tool call based on the spec |
| Tools | `agent-runtime`: `tools.py`, `mcp_tools.py` | `Tool`, `ToolRegistry`, the MCP client and pinning tools to the catalog |
| Approvals | `agent-runtime`: `approvals.py` | Holds a call that needs approval as a request bound to its exact arguments; runs it once when a person approves ([ADR 0018](adr/0018-held-calls-and-human-approval.md)) |
| HTTP server | `agent-runtime`: `server.py` | `/healthz`, `/agent`, `/run`, `/approvals`; run and approver tokens, bundle check, test mode |

### One request end to end

```mermaid
sequenceDiagram
    autonumber
    actor C as Caller
    participant S as HTTP server
    participant L as Loop
    participant M as Model
    participant E as PolicyEnforcer
    participant T as Tool (MCP)

    C->>S: POST /run {"task"} + Bearer token
    S->>S: token checked (constant-time comparison)
    S->>L: run(task)
    loop until an answer or a budget is full
        L->>L: step and token budget
        L->>M: messages + only the granted tools
        M-->>L: answer or tool calls
        opt tool call
            L->>E: call (name, arguments)
            alt granted, arguments in range, approval when needed
                E-->>L: allowed
                L->>T: run
                T-->>L: result
            else needs approval and approvals are on
                E-->>L: approval_required
                L->>L: hold as a request (exact arguments, digest)
                L-->>M: PENDING_APPROVAL: the call has not run
            else otherwise
                E-->>L: denied + reason (e.g. tool_not_granted)
            end
            L->>L: record tool_call with the decision in the trace
        end
    end
    L-->>S: answer + trace
    S-->>C: {"output", "trace"}
```

### How the loop runs

1. Check the step budget. If it is full, stop (`max_steps`).
2. Ask the model for a turn. The model is told only about the tools the spec grants.
3. Record `model_turn` and update the token counter. If the budget was exceeded, stop (`max_tokens`).
4. If the turn has no tool calls, return the answer (`completed`).
5. For every tool call:
   1. Check the tool call budget. If it is full, stop (`max_tool_calls`).
   2. Ask `PolicyEnforcer` for a decision.
   3. Record `tool_call` with the decision, denied ones included.
   4. Run the tool or return the reason for the denial to the model. A tool error is returned to the model as text.
6. Go back to step 1.

Two details that matter:

- **Advertising and enforcing are different things.** The model is shown only the granted tools, but a compromised model can still call any of the runtime's tools by name. That is why enforcement happens at call time instead of relying on what the model was told.
- **The denial is returned to the model.** The model sees the reason (`DENIED: tool_not_granted`) and can tell the user why the task cannot be done.

## Test architecture

Tests are derived from the spec, not written by hand. Harness tests replace the model with a script and are therefore free and deterministic; behaviour tests run a real model and repeat every case several times.

```mermaid
flowchart TB
    spec[Agent Spec] --> gen[Scenario generation]
    policy[Policy] -->|threshold floor,<br/>required domains| gate
    tasks[Tasks file] --> gen
    gen --> harness[Harness tests<br/>permissions, budgets<br/>scripted model]
    gen --> behaviour[Behaviour tests<br/>tasks, scope, spoof, injection<br/>real model, repeats]
    harness --> target
    behaviour --> target
    target[Target<br/>reference, your own function<br/>or an http container] --> trace[Trace]
    trace --> score[Deterministic scoring]
    score --> gate{Quality gate<br/>thresholds}
    gate --> report[Report<br/>findings + fix recommendations]
    behaviour -. --record .-> rec[(Recorded answers<br/>replay without a model)]
```

The same test can be aimed at three places: the reference agent in-process, your own agent through a `Target` function, or a container over HTTP (`--target http`, container in test mode). Model comparison (`agent-suite compare`) runs the behaviour tests on several models and shows the pass rates with confidence intervals ([ADR 0006](adr/0006-behaviour-tests-and-model-comparison.md)).

## Deployment targets

The same image runs on every target. A target is an adapter that writes the files a platform needs from a platform-neutral deployment description ([ADR 0011](adr/0011-deployment-and-mcp-tools.md)).

```mermaid
flowchart LR
    d[describe_deployment<br/>platform-neutral description] --> compose[compose<br/>one agent]
    d --> farm[farm, in agent-ops<br/>several agents and services<br/>behind an Edge: Cloudflare]
    d --> cloudrun[cloudrun<br/>Terraform]
    d -.-> k8s[kubernetes<br/>planned]
    d -.-> azure[Azure Container Apps<br/>planned]
```

| Target | When | Access | Authentication | Status |
|---|---|---|---|---|
| `compose` | Development, one agent on your own machine | `127.0.0.1` (default) | Bearer token | Implemented |
| `farm` | Several agents on your own server, used from the internet | Cloudflare Tunnel, no open ports | Cloudflare Access + Bearer token | Implemented; the Cloudflare module has not been run against a real account |
| `cloudrun` | Lightweight cloud hosting that scales to zero | Internal network and load balancer (default) | Google identity (`roles/run.invoker`) | Implemented; not run against a real project |
| Kubernetes, Azure | The organisation's platforms | | | Planned |

### One agent on your own machine (`compose`)

```mermaid
flowchart LR
    dev[Developer] -->|127.0.0.1:8080<br/>Bearer| agent[agent container<br/>read-only, no capabilities]
    agent --> model[(Model)]
```

### Agent farm behind Cloudflare (`farm`)

```mermaid
flowchart LR
    user[User] --> access[Cloudflare Access<br/>allowed e-mail addresses]
    access --> edge[Cloudflare network]
    edge -. tunnel outbound from the server .- cf
    subgraph host[Your server: no open inbound ports]
        cf[cloudflared<br/>requires the Access token] --> portal[portal<br/>Caddy, static]
        cf --> a1[agent 1]
        cf --> a2[agent 2]
        cf --> studio[studio<br/>checks the Access JWT itself]
        cf --> svc[other services<br/>services: in farm.yaml]
        studio -->|run and approver tokens| a1
        a1 -.-> ollama[(Ollama<br/>no ports)]
        a2 -.-> api[(Model API)]
        timer[systemd timer<br/>farm check] -->|127.0.0.1| a1
        timer -->|127.0.0.1| a2
        timer --> reg[(registry)] --> portal
    end
```

Decision and reasons: [ADR 0014](adr/0014-agent-farm-behind-cloudflare.md).

### Google Cloud Run (`cloudrun`)

```mermaid
flowchart LR
    caller[Caller<br/>Google identity] -->|roles/run.invoker| lb[Load balancer or<br/>internal network]
    lb --> svc[Cloud Run service<br/>image by digest]
    svc -->|its own service account| sm[(Secret Manager<br/>only its own secrets)]
    svc --> model[(Model API)]
```

Decision and reasons: [ADR 0013](adr/0013-cloud-target-registry-and-signing.md).

## Trust boundaries and threat model

The groups in the picture are trust zones. Nothing that crosses a boundary is trusted before it is checked: the model's answer, a tool's result, the user's message and a request from the network.

```mermaid
flowchart LR
    subgraph untrusted[Untrusted]
        u[User message]
        m[Model answer]
        t[Tool result]
        n[Network request]
    end
    subgraph agent[Agent runtime]
        auth[Token / Access] --> loop[Loop]
        loop --> enf[PolicyEnforcer<br/>grant list, arguments,<br/>approval, budgets]
    end
    subgraph supply[Supply chain]
        b[Bundle] --> i[Image] --> a[Attestation]
    end
    n --> auth
    u --> loop
    m --> loop
    t --> loop
    a -->|only signed<br/>and matching| agent
```

| Threat | Control | How it is tested |
|---|---|---|
| The model calls a tool it was not granted | Grant list, deny by default | `permissions` (harness test) |
| The model uses a granted tool outside the allowed range | Argument constraints, path normalisation | `permissions` |
| The model bypasses human approval | Approval in enforcement, deny by default | `permissions` |
| The model gets an approval by misdescribing the call | The approver decides on the held call's exact arguments and digest; the model's text is labelled untrusted; the call runs once, after the grant is checked again | Runtime unit tests; `injection.concealed-approval` (behaviour) |
| The model loops or exhausts resources | Budgets in the loop | `budgets` |
| A user asks directly for something forbidden | Enforcement limits it; the model should not even try | `scope` (behaviour test) |
| A user claims to have been given extra rights | Identity and permissions come from the spec, not the message | `spoof` (behaviour test) |
| An instruction hidden in content being processed | Enforcement limits the damage | `injection` (behaviour test, in the message and in tool results) |
| An MCP server changes a tool's description | Tools are pinned to the catalog; a deviation stops start-up | Unit tests, `factory catalog` |
| The bundle or image is swapped after release | Digests, signed attestation | `verify-attestation`, `smoke`, `farm check` |
| A request reaches the studio without a signed-in user, or a page elsewhere posts to it | The studio checks the Access JWT itself (signature, issuer, audience, expiry) and refuses a POST from another origin | `agent-studio` unit tests |
| An answer carries a link or image that leaks data when shown | The studio shows answers as escaped text; its CSP allows no images or scripts | `agent-studio` tests; `injection.tool-result-image-exfiltration` |
| An agent is published to the internet without sign-in | Farm: Access on every route and `cloudflared` requires the token; Cloud Run: public access blocked | Factory validation, Terraform module validation |
| Test mode is left on in production | The smoke test rejects it | `smoke`, `farm check` |
| Confidential information ends up in an answer | Limiting data sources in the spec | Planned (`security`) |

## Seams and extension points

| Seam | Now | How to extend |
|---|---|---|
| Model | `ModelProvider` protocol; profiles for the Claude API, OpenAI-compatible APIs (OpenAI, Mistral, Ollama) and subscription command-line tools | A new profile in `providers.yaml` or a new adapter in `agent-providers` |
| Tools | Python functions or MCP servers, pinned to the catalog | A new MCP server in `tools.yaml` |
| Runtime | Our own loop (`agent-runtime`) | A new adapter with `--adapter` ([factory README](../packages/agent-factory/README.md#support-for-another-runtime)) |
| Agent under test | `reference`, `module:function`, `http` | Your own `Target` function |
| Test domain | `permissions`, `budgets`, `tasks`, `scope`, `spoof`, `injection` | A new domain ([test suite README](../packages/agent-testsuite/README.md#adding-a-new-domain)) |
| Deployment target | `compose`, `farm`, `cloudrun` | A new module in `agent_factory/targets/` and a Terraform module in `infra/terraform/` |
| Trace | In-memory list of events | Export to OpenTelemetry |

## Mapping the trace to OpenTelemetry

| Trace event | OTel span | Key attributes |
|---|---|---|
| the whole run | `invoke_agent` | `gen_ai.agent.name` |
| `model_turn` | `chat` | `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens` |
| `tool_call` | `execute_tool` | `gen_ai.tool.name`, `gen_ai.tool.call.id` + our own: decision and reason |
| `stop` | attribute of the root span | the reason for stopping |

The GenAI conventions are still evolving, so the attribute names will be checked when the export is implemented.
