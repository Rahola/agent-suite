# Documentation

Where to start depends on what you are doing.

## Documents

| Document | What it contains | Read when |
|---|---|---|
| [README](../README.md) | What this is, the packages, quick start | You are starting |
| [End-to-end run](demo/end-to-end.md) | A real run from governance documents to a release gate, with the gaps it found | You want to see the chain work, and where it does not |
| [Pipeline slice 1](demo/pipeline-slice-1.md) | Stages 4-6 in `agent-pipeline`: the end-to-end check CI runs, how to make the recordings, and the real run still to do | You want to run the pipeline, or check what it proves |
| [Use cases](use-cases.md) | Fourteen situations end to end, each with a sequence diagram: who, starting point, commands, result | You want to do something specific |
| [Install on a local server](install-with-an-agent.md) | The installer (`install/install.sh`, `upgrade.sh`, `uninstall.sh`), and how a coding agent runs it safely | You want everything on your own server in one go |
| [Server setup](server-setup.md) | An agent farm on your own server: preparing Cloudflare, setting up the server, setup with a coding agent, rollback | You are deploying the farm step by step |
| [User guide](user-guide.md) | Installation, commands and options, troubleshooting | You are running commands |
| [Guidelines and good practices](guidelines.md) | Decision trees, writing specs and policies, secrets, checklists, maintenance, what to avoid | You are making decisions or preparing a release |
| [Architecture](architecture.md) | The system in its environment, packages, life cycle, artefacts, runtime behaviour, targets, threat model | You want to understand the structure or change the code |
| [C4 model](c4.md) | Context, containers, components, deployment and a dynamic view, in C4 notation | You want the structure level by level, or need diagrams for a review |
| [Decisions (ADR)](adr/README.md) | Why things are done this way | You question a solution or make a new one |
| [Roadmap](roadmap.md) | What is done and what is coming | You are planning what comes next |
| [Ideas](ideas/) | Plans not yet fully implemented | You are thinking about the next step |
| [Portal design](design/portal/README.md) | The portal as a consumer catalog, skills first: mockup, palette, gaps before building | You are working on the portal's look |
| [AGENTS.md](../AGENTS.md) | Instructions for a coding agent | You hand work to an agent |

The packages' own READMEs give the details: [agent-studio](../packages/agent-studio/README.md), [agent-spec](../packages/agent-spec/README.md), [agent-runtime](../packages/agent-runtime/README.md), [agent-providers](../packages/agent-providers/README.md), [agent-testsuite](../packages/agent-testsuite/README.md), [agent-factory](../packages/agent-factory/README.md). The factory's overall plan and target platforms: [factory/README.md](../factory/README.md).

## Reading paths by role

```mermaid
flowchart LR
    subgraph gov[Governance owner]
        g1[Use case UC1] --> g2[Guidelines: writing<br/>the policy] --> g3[agent-spec:<br/>Policy v0.1]
    end
    subgraph arch[Architect / designer]
        a1[Architecture] --> a2[Use cases<br/>UC2–UC5, UC11–UC12] --> a3[Guidelines: writing<br/>the spec] --> a4[ADRs]
    end
    subgraph ops[Operator]
        o1[Use cases<br/>UC6–UC10, UC13] --> o2[Guidelines: checklist<br/>and maintenance] --> o3[Install on a<br/>local server] --> o4[agent-factory and<br/>agent-ops READMEs]
    end
    subgraph dev[Developer]
        d1[User guide] --> d2[Architecture:<br/>packages and seams] --> d3[Package<br/>READMEs]
    end
```

| Role | First | Then | Deeper |
|---|---|---|---|
| Governance owner | [UC1](use-cases.md#uc1-organisation-policy-from-governance-documents) | [Writing the policy](guidelines.md#writing-the-policy) | [Policy v0.1](../packages/agent-spec/README.md#organisation-policy-v01), [ADR 0005](adr/0005-organisation-policy.md), [ADR 0007](adr/0007-policy-from-documents-with-a-skill.md) |
| Architect, agent designer | [Architecture](architecture.md) | [UC2–UC5](use-cases.md#uc2-a-new-agent-from-a-need), [writing the spec](guidelines.md#writing-the-spec) | [Agent Spec](../packages/agent-spec/README.md), [test suite](../packages/agent-testsuite/README.md) |
| Operator | [UC6–UC10](use-cases.md#uc6-a-signed-release-on-your-own-machine) | [Checklist](guidelines.md#checklist-before-deployment), [maintenance](guidelines.md#maintenance) | [agent-factory](../packages/agent-factory/README.md), [ADR 0013](adr/0013-cloud-target-registry-and-signing.md), [ADR 0014](adr/0014-agent-farm-behind-cloudflare.md) |
| Developer | [User guide](user-guide.md) | [Packages and seams](architecture.md#packages-and-dependencies) | Package READMEs, [AGENTS.md](../AGENTS.md) |

## Diagrams

The diagrams are written in Mermaid, which GitHub draws directly. They are text, so they are updated in the same change as the code.

| Diagram | Document |
|---|---|
| The system in its environment | [Architecture](architecture.md#the-system-in-its-environment) |
| Packages and dependencies | [Architecture](architecture.md#packages-and-dependencies) |
| Life cycle and gates | [Architecture](architecture.md#life-cycle-from-a-need-to-a-running-agent) |
| The artefact chain | [Architecture](architecture.md#artefacts-and-how-they-are-checked) |
| A request end to end (sequence) | [Architecture](architecture.md#one-request-end-to-end) |
| Test architecture | [Architecture](architecture.md#test-architecture) |
| Deployment targets: compose, farm, Cloud Run | [Architecture](architecture.md#deployment-targets) |
| Trust boundaries | [Architecture](architecture.md#trust-boundaries-and-threat-model) |
| Use case overview and costs | [End-to-end run](demo/end-to-end.md) | A real run from governance documents to a release gate, with the gaps it found | You want to see the chain work, and where it does not |
| [Use cases](use-cases.md) |
| Where to deploy, which model access (decision trees) | [Guidelines](guidelines.md#making-choices) |
| How the test suite works | [agent-testsuite](../packages/agent-testsuite/README.md) |
| Agent farm | [agent-ops](../packages/agent-ops/README.md#agent-farm) |
| Server setup steps | [Server setup](server-setup.md) |
| Install everything with one script | [Install on a local server](install-with-an-agent.md) |
| Two-page printable guides: the studio, the command line | [Quick guides](guides/README.md) |
| Turn on the studio's Build and Define after installing | [The studio's Build and Define](studio-build-and-define.md) |
