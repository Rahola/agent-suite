# Proposal A: validation kit

Back to the [overview](README.md). Smallest slice that is a product: the checks that cost nothing, delivered where agent and skill repositories already run them.

## The idea

Most of what caught problems in the e2e run was static and free: `validate`, `lint` against the policy and tool catalog, `spec diff`, `policy sources --strict`, and, for skills, the registry checks. Package exactly those, plus an optional behaviour run, as something a repository adds in one step.

## What is delivered

1. **`agent-suite ci`**: one command that finds the agent specs, skills and policy in a repository (by a small `agent-suite.yaml`, or by convention), runs every static check, and writes a machine-readable result and a human summary. Exit code is the gate.
2. **A GitHub Action** (`uses: ...@v1`) and a **container image** with the same command, so other CI systems can run it. Pinned versions; no network access needed for the static checks.
3. **Record and replay for behaviour tests.** A maintainer records a model run once (the recorder exists in the test suite); CI replays it against changed specs at no cost, and fails if the recording no longer matches the spec's digest, which tells the author to re-record. A live run stays an explicit, labelled job.
4. **A pull request comment and a flowchart report.** The result is posted as a comment and attached as a static HTML page showing the stages that apply (static checks, gate, behaviour evidence) as the flowchart in the overview, from a minimal run ledger written by the command.

## Architecture

```mermaid
flowchart LR
    R[Agent or skill repository] -->|pull request| CI[CI job: agent-suite ci]
    CI --> S[static checks<br/>validate, lint, diff, sources]
    CI --> P[replay of recorded<br/>behaviour runs]
    S --> L[run ledger + summary]
    P --> L
    L --> C[PR comment]
    L --> H[flowchart report page<br/>CI artefact]
```

## Portability

A Python package set published to an index, one container image, one action. Nothing else to host. The policy and tool catalog are files in the repository or fetched from a named location, so an organisation's policy can be shared across many repositories.

## Flowchart in the UI

Static page, one per CI run, from the ledger. Stages that do not apply (no human approvals in CI, no deploy) are not drawn; the pull request review stands in for the approval diamonds and is shown as such.

## Effort and risk

Small to medium. Most pieces exist: the checks, the recorder, the manifests. New: repository discovery, the `ci` command, the action, replay-versus-digest rules, the report page.

Risks: replay can give a false sense of safety (a recording says nothing about a changed model); mitigation is that the report states which model and date a recording is from, and that a model change invalidates it. Policy distribution across repositories needs a versioning rule.

## What it does not solve

Stages 1–3 (making the policy, the need, the spec) are not part of it; neither is deploy, monitoring or any approval beyond the pull request. It validates work; it does not guide the process.

## First slice

`agent-suite ci` on this repository's own examples, with the ledger and the report page, then the action. The smallest of the three; no estimate is given because nobody has sized the replay rules yet.
