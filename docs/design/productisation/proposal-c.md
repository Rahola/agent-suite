# Proposal C: platform

Back to the [overview](README.md). A self-hosted service that owns runs, approvals and evidence, with a live UI.

## The idea

A control plane that organisations install once and use for many agents and skills: people submit governance documents and needs, the service runs the pipeline's stages in sandboxed workers, collects approvals from named people, keeps the evidence in a database, and shows every run as the flowchart. The farm becomes one of several deployment targets.

## What is delivered

1. **A service** (API + web UI + database) with projects (an agent or a skill collection), runs, stage records as in the ledger, artefact storage and an audit log.
2. **Workers** that run stages in containers with the minimum tools each needs (the headless skill problem is solved once, in the worker image), with model access through provider profiles and a per-organisation spend limit.
3. **Identity and approvals:** sign-in through the organisation's identity provider; approvals are signed actions by a person with the right role (policy owner approves policies, agent owner approves specs). The approver in the ledger is real.
4. **Integrations:** a Git provider (specs, needs and policies live in repositories; the service opens pull requests with its outputs), CI (as in A), and deploy targets (the farm, cloud run).
5. **The live flowchart UI:** the overview chart per run, live status, drill-down, comparison of revisions, and an overview of all agents and skills by their last gate result.

## Architecture

```mermaid
flowchart TB
    U[people] --> UI[web UI]
    UI --> API[API]
    API --> DB[(database<br/>runs, ledger, audit)]
    API --> ST[(artefact store)]
    API --> Q[job queue]
    Q --> W[workers<br/>sandboxed containers]
    W --> M[model providers]
    W --> G[Git provider]
    W --> D[deploy targets<br/>farm, cloud]
    IDP[identity provider] --> API
```

## Portability

Shipped as container images and a deployment recipe (Compose first, Kubernetes later). Customers host it. A hosted offering is a separate decision with its own security and data-handling obligations.

## Flowchart in the UI

The best of the three: live, many runs, history, role-aware (a policy owner sees what waits for them).

## Effort and risk

Large. Almost everything beyond the commands is new: service, database, queue, worker sandboxing, identity, storage, upgrade path. It also makes the product a target: the service holds model keys and approvals.

Risks: scope (it can swallow the project before anyone outside uses the process); security of a service that runs agent-written outputs; competing with existing governance and MLOps platforms; the [gateway idea](../../ideas/agent-portal.md) already concluded that off-the-shelf technology should be used wherever it exists.

## What it does not solve by itself

It does not make the process better; it makes it visible and shared. If the process is not yet right (the e2e run found six gaps), a platform freezes those gaps in a larger surface.

## First slice

Not a slice of C: C builds on B's ledger and runner. The honest first step is B; C is the option to revisit when there are several users who need one shared record.
