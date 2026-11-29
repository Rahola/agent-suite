# Architecture decision records (ADR)

Every significant decision is recorded in its own file: context, decision, consequences. A decision is not edited afterwards. If it is reversed, a new ADR is written that refers to the old one.

| # | Decision | Status |
|---|---|---|
| [0001](0001-agent-spec-as-shared-contract.md) | The Agent Spec is the shared contract of the factory and the test suite | Accepted |
| [0002](0002-assume-the-model-is-compromised.md) | Enforcement happens outside the model and is tested assuming the model is compromised | Accepted |
| [0003](0003-monorepo-and-package-boundaries.md) | One repository, four packages with one-way dependencies | Accepted |
| [0004](0004-models-behind-profiles.md) | Models behind profiles, three ways of access | Accepted |
| [0005](0005-organisation-policy.md) | The organisation Policy is an artefact of its own and sets the floor for thresholds | Accepted |
| [0006](0006-behaviour-tests-and-model-comparison.md) | Behaviour tests as repeats, deterministic scoring, recordable answers | Accepted |
| [0007](0007-policy-from-documents-with-a-skill.md) | The policy is created from governance documents with an agent skill, and quotes are checked mechanically | Accepted |
| [0008](0008-behaviour-tests-in-the-quality-gate.md) | Behaviour tests belong to the quality gate when a threshold is set for them | Accepted |
| [0009](0009-design-agent-and-change-guard.md) | The design agent is a skill, and a change that widens permissions is stopped mechanically | Accepted |
| [0010](0010-factory-in-three-stages.md) | The factory in three stages, with the agent bundle and an OCI image between them | Accepted |
| [0011](0011-deployment-and-mcp-tools.md) | Deployment through target adapters, tools as MCP services, tests with stub tools | Accepted |
| [0012](0012-agent-neutral-skills.md) | Skills that are agent-neutral, with their own registry and installer | Accepted |
| [0013](0013-cloud-target-registry-and-signing.md) | Cloud Run target, registry and portal, signed releases | Accepted |
| [0014](0014-agent-farm-behind-cloudflare.md) | An agent farm on one server behind Cloudflare Tunnel and Access | Accepted |
| [0015](0015-pipeline-and-run-ledger.md) | The pipeline and the run ledger, v0.1 | Accepted |
| [0016](0016-release-needs-an-approved-run.md) | A release needs an approved, signed run ledger | Accepted |
| [0017](0017-risk-assessment-and-audit-package.md) | A risk assessment per agent, and an audit package for each release | Proposed |
| [0018](0018-held-calls-and-human-approval.md) | Calls that need approval are held, and run once when a person approves them | Proposed |
| [0019](0019-agent-studio-web-ui.md) | agent-studio, a web UI over the chain, behind Cloudflare Access | Proposed |
| [0020](0020-module-structure.md) | Module structure: operations out of the factory, infrastructure as its own layer, public APIs only | Accepted |
