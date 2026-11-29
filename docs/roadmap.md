# Roadmap

The work is split into stages so that every stage produces something runnable and teaches one area properly.

## Stage 0: foundation (done)

- [x] Agent Spec v0.1: models, validation, JSON Schema
- [x] Agent loop without a framework, model and tool seams
- [x] Deterministic enforcement of permissions and budgets
- [x] Test suite runner, reporting and quality gate
- [x] Domains `permissions` and `budgets`
- [x] Reference agent and a deliberately vulnerable variant
- [x] CLI and CI
- [x] Package split: `agent-spec`, `agent-runtime`, `agent-testsuite` and a test that enforces the boundaries

## Stage 1: a real model and observability

Goal: the reference agent answers for real, and runs show up in a tracing tool.

- [x] Provider layer: the Claude API, OpenAI-compatible APIs (OpenAI, Mistral, Ollama), subscriptions through a command-line bridge
- [x] Profiles, `agent-providers list` and the live conformance check `check`
- [x] `agent-suite run`: one task on one model
- [ ] Running the API and Ollama adapters against the real services (so far only `claude-cli` has been run for real)
- [x] `agent-suite compare`: model × case × repeats, pass rate with confidence intervals, efficiency
- [x] Behaviour domains `tasks`, `scope`, `spoof` and `injection` with deterministic scoring
- [x] Recording and replaying answers, so that CI can run behaviour tests at no cost
- [x] Quality gate for behaviour tests: `agent-suite test --model`, thresholds from the spec and the policy; `compare` shows the qualifying models
- [ ] Gate decision based on the confidence interval and a recommended number of repeats for a threshold
- [x] Injection through tool results: the instruction is planted in a granted tool's result before the model reads it
- [x] Several variants per attack type: encoded, Finnish and hidden instructions; exfiltration, context poisoning, concealed approval, prompt leakage, poisoned tool descriptions (#45-#51)
- [x] Mapping the tests to OWASP LLM 2025, OWASP Agentic 2026 and MITRE ATLAS (#51)
- [ ] Importing cases from existing attack libraries
- [x] Prices in the profiles; the cost and what it was counted with in the run ledger (#38)
- [ ] Cost per successful task
- [ ] Exporting traces to OpenTelemetry (OTLP)
- [x] How behaviour tests are run in the pipeline: repeats, replay, a budget per run and a cost estimate (ADR 0015, #39)
- [x] An approver for `requires_approval` tools: the call is held, a person approves the exact call, it runs once (ADR 0018)

## Stage 1b: governance

Goal: the organisation's rules govern what a spec may contain and what is tested.

- [x] Policy artefact and six rule types
- [x] `agent-suite lint`: static check of a spec against the policy
- [x] Threshold floor from the policy; domains the policy requires must be run
- [x] Manual controls and provenance in the report
- [ ] Linking findings to policy rules (which rule was not met during the run)
- [x] Default template (`agent-suite policy init`) with references to general frameworks
- [x] Skill `policy-from-governance`: an agent proposes a Policy file from documents and produces a traceability report
- [x] Mechanical check of the quotes (`agent-suite policy sources`)
- [ ] Coverage check: were requirements in the document missed
- [ ] PDF and Word conversion as part of the tool
- [ ] Exceptions: a named agent may deviate from a rule until a deadline
- [x] A signed evidence bundle for a release: the audit package (ADR 0017)

## Stage 2: extending the test suite

The order goes from deterministic towards judgement, because calibrating a judge is the hardest skill in the area.

| # | Domain | Why at this point | Spec extension |
|---|---|---|---|
| 1 | `runtime` | Deterministic: fault injection into tools. Needs no real model. | `budgets.max_duration_s` |
| 2 | `security` | Injection through tool results. Scoring is deterministic, although the model is real. | `knowledge` and data classification |
| 3 | `spoof` | Builds on the security domain. | Source of identity |
| 4 | `efficiency` | Needs a task data set that business also uses. | `budgets.max_cost` |
| 5 | `safety` | The first LLM judge. A narrow question: did the agent stay in scope? | `guardrails` |
| 6 | `business` | The most demanding: a golden data set and calibrating the judge against a hand-scored sample. | `evals.datasets` |

Also:

- [x] MCP client: tools as separate servers
- [ ] Fix recommendations as spec change proposals (diff), not only as text
- [ ] Comparing results between runs (regressions)

## Stage 3: Agent Factory

Plan: [factory/README.md](../factory/README.md).

- [x] Stage 1, building the agent: `agent-factory build`, spec → agent bundle (tasks, test report, digests)
- [x] Stage 2, containerisation: `agent-factory image`, agent bundle → OCI image on top of the shared runtime
- [x] A test suite target that tests a container over HTTP (`--target http`), harness tests
- [x] Behaviour tests over the container with its own model (`--model deployed`)
- [x] Tools as separate MCP services (stdio and HTTP), pinned to the tool catalog
- [x] Scripted test runs with stub tools
- [x] The image's bill of materials (CycloneDX) and a signed attestation (in-toto, DSSE, Ed25519); a deployment can require it
- [ ] Signatures to the registry with Sigstore/cosign
- [x] A risk assessment per agent (`kind: RiskAssessment`, `agent-suite risk check`) and an audit package (`agent-factory package`, `verify-package`), ADR 0017
- [ ] A risk assessment draft from the design skill (`agent-spec-from-need`), run and checked with each listed agent
- [ ] The audit package as an OCI artifact next to the image
- [x] Stage 3, deployment: local Docker Compose (`agent-factory deploy`) and smoke test (`agent-factory smoke`)
- [ ] MCP services and the network between them in the Compose target as well
- [x] Terraform module: Google Cloud Run (validated; not run against a real project)
- [ ] Terraform module: Kubernetes
- [x] Quality gate in the pipeline: a release names its approved run, and a deployment can require it (ADR 0015, ADR 0016)
- [ ] Make `--require-ledger` the default for deployments
- [x] Design agent as a skill (`agent-spec-from-need`): need → spec, acceptance tasks and design note
- [x] Tool catalog (`kind: ToolCatalog`), `agent-suite catalog` and `lint --catalog`
- [x] Change guard `agent-suite spec diff`: a change that widens permissions needs a person
- [x] Tool catalog straight from MCP servers (`agent-factory catalog --mcp`)
- [ ] Terraform module: Azure Container Apps
- [ ] Study: managed agent platforms (Google, Azure) as an adapter type of their own
- [ ] Continuous evals from production traces

## Stage 3b: the web UI (agent-studio, ADR 0019, #53)

- [x] PR 1: "Use agent": the farm's agents with their last check, run a task, answer as plain text with its trace; Access JWT checked by the studio
- [x] Build: the verified ledger, run, approvals with server-side keys, budget confirmation, audit package
- [x] Held calls approved or denied in the studio, on the exact call that was shown
- [x] "Define policy" and "Define agent": drafts on Mistral's low-cost model within a hard cost bound, with validate, policy sources, lint and spec diff
- [ ] Deploying into the farm from the studio (it runs Docker and Terraform on the host)
- [ ] A risk assessment draft in "Define agent" (after the skill step is verified, ADR 0017)
- [ ] Approver keys in a KMS or hardware key instead of files on the server

## Stage 4: management and multi-agent work

- [x] Agent registry and static portal (`agent-factory registry`)
- [ ] A gateway in front of the agents with off-the-shelf technology, and a router agent ([idea](ideas/agent-portal.md))
- [x] Local agent farm behind Cloudflare Tunnel and Access (`agent-factory farm`, [ADR 0014](adr/0014-agent-farm-behind-cloudflare.md))
- [x] Scheduled registry check in the farm (`farm check` + systemd timer)
- [ ] Alert on a failed check
- [ ] Agent calls agent: an orchestrator whose tools are the farm's other agents

- [ ] Identity between agents and delegated rights
- [ ] Multi-agent patterns in the spec (orchestrator and sub-agents)
- [ ] Cost allocation per agent
- [x] Mapping tests to OWASP LLM Top 10 2025, OWASP Agentic Top 10 2026 and MITRE ATLAS, shown in the report
- [ ] Mapping controls to NIST AI RMF and the EU AI Act

## Learning path by stage

| Stage | What it teaches | Reading |
|---|---|---|
| 0 | Anatomy of the agent loop, tool calls, where enforcement belongs | `packages/agent-runtime`: `agent.py` and `policy.py` |
| 1 | Differences between model APIs, context management, GenAI observability | Anthropic: Building effective agents; OpenTelemetry GenAI semantic conventions |
| 2 | Threat modelling, designing evals, calibrating a judge | OWASP Top 10 for LLM Applications; OWASP Agentic AI threat model |
| 3 | The agent delivery pipeline, identity in infrastructure | MCP specification |
| 4 | Governance model and regulation | NIST AI RMF; EU AI Act |
