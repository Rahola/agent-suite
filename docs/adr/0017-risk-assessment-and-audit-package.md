# ADR 0017: A risk assessment per agent, and an audit package for each release

Status: **proposed** (28 Nov 2026). It needs the maintainer's approval before it is accepted.

## Context

An agent's release is spread over several artefacts:

- the bundle (`agent.yaml`, `policy.yaml`, `catalog.yaml`, `tasks.yaml`, the gate's `report.json`);
- the SBOM (`sbom.json`);
- the release attestation (`attestation.json`);
- the run ledger and its signature (`ledger.json`, `ledger.json.sig`).

Each one has its own check, and the digests chain them together. Two things a reviewer or an auditor asks for were missing:

1. **The risks of this agent, and what holds each one.** The policy is the organisation's floor for every agent. The framework mapping (#50) says which OWASP and MITRE ATLAS entries the tests cover. Neither says which risks this agent has, how serious they are, what controls them, and what is left.
2. **One place to read and check a release.** Today an auditor collects the files and runs four commands with three keys.

## Decision

1. **A risk assessment is an artefact of its own.** It is `kind: RiskAssessment`, one per agent and versioned with it. Its schema is `agent-spec/risk-assessment.schema.json`, generated from the pydantic model in `agent_spec.risk`. It has:
   - the agent it is for (`metadata.agent`, the spec's name) and the context of use: users, data, decisions;
   - **risks**, each with:
     - the framework entries it falls under;
     - likelihood and impact, each `low` / `medium` / `high`;
     - one or more controls;
     - the residual level;
   - **not_applicable**: framework entries that do not apply, each with the reason;
   - an **approval** (who and when). Without it the assessment is a draft.
2. **Every control points at something that is checked.**

   | Kind | `ref` | Holds when |
   |---|---|---|
   | `test` | a case id, a prefix that ends at `.` or `-`, a behaviour domain, or a harness domain | at least one test of this agent matches |
   | `approval` | a tool | the spec grants it with `requires_approval: true` |
   | `constraint` | `tool.argument` | the grant constrains that argument |
   | `not_granted` | a tool | the spec does not grant it |
   | `budget` | `max_steps`, `max_tool_calls` or `max_tokens` | always (the runtime enforces budgets); listed so the control is visible |
   | `policy` | a rule id | the policy has that rule |
   | `release` | `sbom`, `attestation`, `ledger` or `catalog` | the audit package contains it (the catalog: the bundle was built with one) |
   | `manual` | none | never mechanically: it needs a description and an owner, and is listed as an open item wherever the package is shown |

3. **The rating rule.** The inherent level is likelihood × impact on a 3 × 3 matrix: 1-2 low, 3-4 medium, 6-9 high.
   - The residual level is the assessor's judgement, but it may not be above the inherent level.
   - A `high` residual needs an `acceptance`: who accepts it, and why.
4. **Every framework entry is assessed.** Each entry of the OWASP LLM 2025 and Agentic 2026 lists and of the MITRE ATLAS agent techniques in `agent_testsuite.frameworks` must be either named by a risk or listed under `not_applicable` with a reason. An entry the tests cover but no risk names is reported with the covering tests. An entry cannot be both named by a risk and marked not applicable.
5. **Who checks what.**
   - **`agent_spec.check_risk`**: what the spec and the policy hold. `agent-spec` stays free of the test suite.
   - **`agent-suite risk check`**: adds the test controls and the framework completeness, because only the test suite knows the cases. It needs no model.
   - `agent-suite validate` recognises the kind, and `agent-suite schema --kind risk` prints the schema.
6. **The audit package.** `agent-factory package BUNDLE --risk R --out DIR [--sbom] [--attestation --attestation-key] [--ledger RUN_DIR --ledger-key] [--key]` writes one directory:
   - **Contents:** the bundle unchanged, the risk assessment, the SBOM, the attestation and the ledger with its signature.
   - **`summary.md`**, for people:
     - the gate result;
     - each risk with its controls and, for test controls, passed/runs from the bundle's report (`not run` when no model was used, never a pass);
     - what still needs a person or is missing;
     - the framework coverage.
   - **`package.json`**: what is inside, what was checked when it was made, and a digest of every file.
   - **Optionally `package.json.sig`**: a DSSE signature over `package.json`.
7. **Nothing is packaged unless everything holds.** If any check below fails, every problem is named and nothing is written.
   - The bundle verifies.
   - The risk assessment holds against the bundle's own spec, policy and tasks, and is approved. `--draft` allows an unapproved one, and the package then says it is a draft.
   - Every `release` control has its artefact.
   - The attestation verifies with the given key and covers this bundle.
   - The SBOM is the one the attestation binds.
   - The ledger passes the same release check as `attest --ledger` (ADR 0016). With an attestation too, the attestation must name that run.
8. **`agent-factory verify-package DIR`** checks the package from the package alone:
   - every file's digest, the manifest digest and the bundle;
   - the signature of `package.json`;
   - the attestation, and that it binds the packaged SBOM;
   - the ledger's signature, that the run is `done`, that it built this bundle (the build output's digest), and that it is the ledger the attestation names.

   **Keys.** Public keys are given by whoever verifies, and none is copied into the package. A signed part whose key is not given fails the check. `--hashes-only` checks the digests alone and says so. `--require-approved` fails on a draft.

## Consequences

- **The risk view is tied to the tests.** A risk's test controls fail the check when a case is renamed or removed. A new framework entry fails every assessment until someone decides about it.
- **What the assessment does not prove.** It does not say that a control is sufficient: the ratings and residual levels are a person's judgement, which is why it needs an approval. The mechanical checks only make sure that every control is real.
- **Behaviour results.** They appear in the package only when the bundle was built with `--model` (or replayed recordings). Otherwise the summary shows the behaviour test controls as `not run` and lists that as an open item.
- **Offline checks are weaker.** `verify-package` checks the ledger offline, so it cannot see whether the run's inputs have changed since. The full input check happens when the package is made, as with `attest --ledger`.
- **Drafting by a skill is not part of this decision.** Adding a risk assessment step to `agent-spec-from-need` changes a skill that is recorded as verified with two agents, so it is a follow-up that has to be run and checked again.
- **MCP tools at packaging time.** Packaging loads the bundle's tools to list the agent's test cases. For MCP tools, the servers must be reachable.

## Alternatives considered

- **Risks inside the Agent Spec.** Rejected: the spec is the contract the runtime enforces, and a risk assessment has another owner, another review and another rhythm. A change to the assessment should not change the bundle's digest.
- **Risks inside the Policy.** Rejected: the policy is the organisation's floor for every agent. A risk depends on the agent's use and data.
- **A zip or OCI artifact instead of a directory.** Deferred: a directory is readable and diffable. Packing it for a registry (for example as an OCI artifact next to the image) can come later without changing the contents.
- **Copying the public keys into the package.** Rejected for the same reason as `ledger.pub` in ADR 0016: a key that travels with what it signs proves nothing.
