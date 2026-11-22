# Proposal B: pipeline runner

Back to the [overview](README.md). The process itself becomes a product: a declared pipeline, a run ledger, one command that runs it.

## The idea

Today the chain is a document and a person. Make it a file. A `pipeline.yaml` declares the stages from the overview, their inputs and outputs, their gates and where a human must approve. A runner executes it, writes the run ledger, stops at approval points and at failed gates, and can resume. The same pipeline runs interactively on a laptop or as a headless job.

## What is delivered

1. **A pipeline file format** (`agent-suite/pipeline-v0.1`): stages, artefact paths, which command or skill runs, the gate and its thresholds' source (the policy), approval points and their approvers. A default pipeline for "agent from governance documents to a released bundle", and one for skills.
2. **`agent-suite pipeline run|status|approve|resume`.** `run` executes stages in order and stops at the first approval or failed gate. `approve` records a named person's approval in the ledger. `resume` continues. A failed behaviour stage opens a new revision of the spec stage; the runner has no way to loosen a threshold.
3. **The run ledger** from the overview, written by the runner, with input and output digests; changing an input marks later stages `stale`.
4. **A skill runner** with a defined contract: how a skill is run by a non-interactive agent (allowed tools, working directory, output folder, timeout), with the failure of the e2e run (writes outside the repository were denied) turned into a documented requirement and a check at the start of the step.
5. **The flowchart report**: a static page generated from the ledger, and the existing portal shows the same view per agent in the farm.
6. **Distribution:** a Python distribution of the packages plus one container image holding the runner, so the whole suite moves as a unit.

## Architecture

```mermaid
flowchart TB
    F[pipeline.yaml] --> RN[runner]
    RN --> ST[stage executors]
    ST --> CMD[commands<br/>agent-suite, agent-factory]
    ST --> SK[skill runner<br/>headless agent, restricted tools]
    RN <--> LG[(run ledger<br/>files)]
    RN --> AP{approval<br/>point}
    AP -->|agent-suite pipeline approve| LG
    LG --> UI[flowchart report<br/>+ farm portal]
```

## Portability

The runner is a CLI over files: it works on a laptop, in CI, or in a container job, with no server. State is the ledger in the working folder (or a repository). Moving the product means moving a package and a pipeline file.

## Flowchart in the UI

The full overview flowchart, with all approval diamonds, revisions stacked on nodes and the failed-gate drill-down. Generated from the ledger; the farm portal embeds it on each agent's page.

## Effort and risk

Medium. New: the pipeline format and runner, the ledger, the skill runner contract, the report page. Reuses the commands, gate, recorder and portal.

Risks: designing a pipeline language that is too general (mitigation: one default pipeline, stages are a closed list in v0.1); approvals as a name in a file are weak evidence (mitigation: bind to the pull request or a signed ledger entry later; in v0.1 say so plainly); headless skill execution depends on an agent tool we do not control.

## What it does not solve

Many users and many runs at once; identities and permissions for approvers; a live view. State is files.

## First slice

The ledger and the report page for a run produced by hand from the existing commands (no runner yet), then the runner for stages 4–6, then the skill runner for stages 1–3. The ledger comes first because proposals A and C also need it.
