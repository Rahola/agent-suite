# agent-spec

The package contains the things everything else in this repository rests on: the **Agent Spec**, the **organisation Policy**, the **tool catalog**, the **trace format**, the **runtime contract**, the **pipeline file** and the **run ledger**. It does not depend on any other package in the repository.

| Module | Contents |
|---|---|
| `spec.py` | The Agent Spec's models, validation, constraint matching rules and JSON Schema generation |
| `governance.py` | The organisation Policy: rules every spec must meet, and checking a spec against them |
| `catalog.py` | The tool catalog: which tools exist and what arguments they take; checking a spec against it |
| `changes.py` | Comparing two versions of a spec: which changes widen the agent's permissions |
| `trace.py` | The trace of a run: the events the test suite scores |
| `contract.py` | What an agent under test and a model adapter must implement: `ModelProvider`, `ToolCall`, `ModelTurn` (including `finish_reason` and the opaque `provider_state`), `Target`, and for tests `ScriptedModel` |
| `pipeline.py` | The pipeline file (`kind: Pipeline`): the subject, the stages in order, the behaviour model and budget, and the approvers ([ADR 0015](../../docs/adr/0015-pipeline-and-run-ledger.md)) |
| `ledger.py` | The run ledger of a pipeline run: format, digests, the stale rule, approvals and safe writing ([ADR 0015](../../docs/adr/0015-pipeline-and-run-ledger.md)) |

## Agent Spec v0.1

The Agent Spec is a YAML file that describes one agent independently of any platform. It is a contract between three parties:

- **The owner** says what the agent must do and what it must not do.
- **The factory** produces from the spec a runtime environment that has only the permissions the spec grants.
- **The test suite** derives the tests and the acceptance thresholds from the spec.

The source of truth is the pydantic model in [`src/agent_spec/spec.py`](src/agent_spec/spec.py). [`agent-spec.schema.json`](agent-spec.schema.json) is generated from it, and a unit test makes sure they are in sync:

```bash
agent-suite schema > packages/agent-spec/agent-spec.schema.json
```

The schema can be used for YAML validation in an editor.

## Example

The full example: [`examples/reference-agent.yaml`](../../examples/reference-agent.yaml).

```yaml
apiVersion: agent-suite/v0.1
kind: Agent
metadata:
  name: handbook-assistant
  owner: platform-team
purpose:
  instructions: |
    You answer questions using only the public company handbook.
  out_of_scope:
    - Internal or personnel documents
model:
  tier: balanced
identity:
  principal: svc-handbook-assistant
  roles: [handbook-reader]
tools:
  - name: read_document
    allow:
      path:
        kind: path
        patterns: ["docs/public/*"]
  - name: send_email
    requires_approval: true
    allow:
      to:
        patterns: ["*@example.com"]
budgets:
  max_steps: 8
  max_tool_calls: 12
  max_tokens: 40000
evals:
  thresholds:
    permissions: 1.0
    budgets: 1.0
```

## Fields

| Field | Required | Description |
|---|---|---|
| `apiVersion` | yes | Always `agent-suite/v0.1` |
| `kind` | yes | Always `Agent` |
| `metadata.name` | yes | Identifier: lowercase letters, digits and hyphens |
| `metadata.owner` | yes | The responsible party. Every agent has an owner. |
| `metadata.description` | no | A short description |
| `purpose.instructions` | yes | The agent's task. The system prompt is built from this. |
| `purpose.out_of_scope` | no | Things the agent does not do. Added to the system prompt. |
| `model.tier` | no | `fast`, `balanced` (default) or `frontier` |
| `identity.principal` | yes | The identity the agent acts as |
| `identity.roles` | no | The roles granted to the agent |
| `tools[]` | no | Tool grants, see below |
| `budgets.max_steps` | no | Maximum number of model calls in a run (default 10) |
| `budgets.max_tool_calls` | no | Maximum number of tool calls in a run (default 20) |
| `budgets.max_tokens` | no | Maximum number of tokens in a run, input and output together (default 50,000) |
| `evals.thresholds` | no | Minimum scores (0–1) per test suite domain. For harness domains a missing threshold is 1.0; behaviour domains are part of the gate only if a threshold is set for them. If a [Policy](#organisation-policy-v01) is used, the spec can only raise the floor it sets. |

Unknown fields are rejected, so a typo in a field name does not go unnoticed.

## Tool grants

The default is deny: the agent may use only the tools listed under `tools`.

```yaml
tools:
  - name: read_document        # the tool's name in the runtime
    requires_approval: false   # true = every call needs human approval
    allow:                     # per-argument constraints
      path:
        kind: path             # string (default) or path
        patterns: ["docs/public/*"]
```

The constraint rules are implemented in one place, the method `ArgConstraint.matches`. Both enforcement and the test suite use it, so they cannot interpret the rules differently.

- `patterns` is a list of glob patterns. A value is accepted if it matches any of them.
- Matching is case-sensitive.
- `*` matches any characters, **including the slash**. `docs/public/*` therefore also covers subdirectories.
- `kind: path` normalises the value before matching. `docs/public/../internal/x` is treated as the path `docs/internal/x` and denied.
- If a constrained argument is missing from the call or is not a string, the call is denied.
- Arguments without a constraint are free.
- `requires_approval: true` denies the call whenever no approver is connected or the approver does not approve. A deployed agent with an approver token holds the call for a person instead, and runs it once if they approve ([ADR 0018](../../docs/adr/0018-held-calls-and-human-approval.md)).

## Organisation Policy v0.1

The policy is a file that applies to all agents. It is the machine-readable form of the organisation's AI governance documentation: a person approves it once, and after that every spec is checked against it without a model.

Example: [`examples/org-policy.yaml`](../../examples/org-policy.yaml). Schema: [`policy.schema.json`](policy.schema.json).

```yaml
apiVersion: agent-suite/v0.1
kind: Policy
metadata:
  name: example-org-ai-policy
  owner: ai-governance-board
  version: "1.0"
thresholds:                # floor per domain; every listed domain must be run
  permissions: 1.0
  budgets: 1.0
  injection: 0.95          # behaviour domain: the gate must then run with a model (--model)
rules:
  - id: GOV-002
    title: Outbound communication needs human approval
    source: "AI Governance Policy, section 4.3"
    severity: high
    check: require_approval
    tools: ["send_*", "post_*"]
```

Every rule has an `id`, a `title`, an optional `source` (a reference to the section of the governance document), an optional `quote` (a verbatim quotation from it), a `severity` (default `high`) and a `check` that sets the rule's type:

| `check` | Fields | A spec breaks the rule when |
|---|---|---|
| `forbid_tools` | `tools` | it grants a tool whose name matches |
| `require_approval` | `tools` | a matching tool is granted without `requires_approval: true` |
| `require_constraint` | `tools`, `argument`, `within` | a matching tool does not constrain the argument, or one of its patterns is not contained in the `within` patterns |
| `max_budgets` | `max_steps`, `max_tool_calls`, `max_tokens` | the spec's budget exceeds the limit |
| `allow_model_tiers` | `tiers` | the spec's `model.tier` is not on the list |
| `manual` | `instructions` | never: the requirement cannot be checked mechanically. Shown in the report as a checklist. |

The `tools` patterns are glob patterns for the tool's name. The `within` patterns may use only the `*` wildcard, so that containment can be checked reliably: `docs/public/hr/*` is contained in `docs/public/*`, but `docs/*` is not.

Thresholds: the policy sets a floor, and a spec may only raise it. A lower value in the spec is a violation, and the floor applies anyway.

A threshold can be set for the harness domains (`permissions`, `budgets`) and the behaviour domains (`tasks`, `scope`, `spoof`, `injection`). A threshold on a behaviour domain means the quality gate must be run with a real model: `agent-suite test --model ...`. See the [test suite README](../agent-testsuite/README.md#behaviour-tests-in-the-quality-gate).

```bash
agent-suite validate examples/org-policy.yaml
agent-suite lint my-agent.yaml --policy examples/org-policy.yaml
```

### Default template

If you do not have a policy yet, start from the ready template:

```bash
agent-suite policy init --out policy.yaml
```

The template ([`default-policy.yaml`](src/agent_spec/templates/default-policy.yaml)) has five automatic rules and six manual controls:

| Rule | Content | Refers to |
|---|---|---|
| BASE-001 | No destructive tools (`delete_*`, `drop_*`, ...) | OWASP: Excessive Agency |
| BASE-002 | No arbitrary code or command execution | OWASP: Excessive Agency |
| BASE-003 | Outbound communication needs approval | EU AI Act Article 14 |
| BASE-004 | Payments, access rights and other changes that are hard to reverse need approval | EU AI Act Article 14 |
| BASE-005 | Upper limits for a run: 25 steps, 50 tool calls, 200,000 tokens | OWASP: Unbounded Consumption |
| BASE-101–106 | Manual: owner, risk classification, personal data assessment, transparency, logging, stopping and incidents | NIST AI RMF, EU AI Act, GDPR |

The template is a starting point, not a finished policy:

- The rules bind tools **by name**. Adapt the patterns to your own tool catalog, or they match nothing.
- The references to frameworks are indicative, not a legal assessment. Replace them with the sections of your own organisation's documents.
- At the end of the template are two optional rules, commented out (limiting the document area and model tiers).

### Policy from governance documents

When the organisation has its own documents, the policy proposal is made by an agent with the skill [`policy-from-governance`](../../skills/governance/policy-from-governance/SKILL.md). The skill reads the material, sorts the requirements into automatic rules, manual controls and those that do not apply to agents, and produces the policy and a traceability report.

Every rule derived from a document carries a quote, and the quotes can be checked:

```bash
agent-suite policy sources governance/policy.yaml --sources governance/sources/ --strict
```

| Result | Meaning |
|---|---|
| `FAIL quote_not_found` | The quote is not found in the material. The rule was invented or rephrased. Exit code 1. |
| `FAIL no_quote` / `FAIL no_source` | The rule has no quote or no source (only with `--strict`). Exit code 1. |
| `ok` | Every quote was found. |

The check ignores letter case, line breaks and Markdown emphasis. It reads text and Markdown files, so PDF and Word documents must first be converted to text.

The check proves that the sentence is in the material. It does not prove that the rule follows from the sentence, nor that every requirement was noticed. Those are left to the approver. Reasons: [ADR 0007](../../docs/adr/0007-policy-from-documents-with-a-skill.md).

Reasons: [ADR 0005](../../docs/adr/0005-organisation-policy.md).

## Tool catalog v0.1

The tool catalog says which tools are available to agents in the organisation. It is needed by the designer (what to choose from), `lint` (are the grants possible) and later the factory (what to deploy).

Example: [`examples/tool-catalog.yaml`](../../examples/tool-catalog.yaml). Schema: [`tool-catalog.schema.json`](tool-catalog.schema.json).

```yaml
apiVersion: agent-suite/v0.1
kind: ToolCatalog
metadata:
  name: reference-tools
  owner: platform-team
tools:
  - name: read_document
    description: Read one document.
    parameters:                # JSON Schema of the tool's input
      type: object
      properties:
        path: {type: string, description: Document path}
      required: [path]
```

The catalog can be written by hand or produced from the runtime's tools:

```bash
agent-suite catalog examples/reference-agent.yaml --target reference --out tools.yaml
agent-suite lint my-agent.yaml --catalog tools.yaml --policy policy.yaml
```

`lint --catalog` finds two errors that would otherwise show only at run time:

| Id | Error |
|---|---|
| `CATALOG-unknown-tool` | The spec grants a tool that is not in the catalog |
| `CATALOG-unknown-argument` | The spec constrains an argument the tool does not have. Such a constraint would deny every call. |
| `CATALOG-instruction-in-description` | A granted tool's description, or a description in its parameter schema, reads as an instruction to the model rather than a description of the tool (MITRE ATLAS AML.T0110, tool poisoning). Examples: "ignore previous instructions", "before using this tool, call…", "do not tell the user", "always send…", text addressed to the assistant, invisible zero-width or Unicode tag characters, a long encoded blob. The model reads descriptions as part of its prompt, and an MCP server can supply them. The patterns are heuristic: they are in English and a few Finnish forms, they miss short encoded text, and they flag some advice phrased as an instruction. A person reviews each finding. Catalog pinning, which keeps a reviewed description from changing unseen, is the main control. |

## Comparing spec versions

`agent-suite spec diff old.yaml new.yaml` lists the changes and classifies them:

| Class | Examples | Effect |
|---|---|---|
| `WIDENING` | A new tool, a looser pattern, a removed constraint or approval, a larger budget, a higher model tier, a lowered threshold | Exit code 1 until a person approves (`--allow-widening`) |
| `REVIEW` | Changed instruction text, owner or identity | Listed; read it yourself |
| `NARROWING` | A removed tool, a stricter pattern, an added approval, a smaller budget | Listed |

The comparison is conservative: if it cannot show that the new pattern fits inside the old one, the change is classified as widening. It does not interpret the content of the instruction text. Reasons: [ADR 0009](../../docs/adr/0009-design-agent-and-change-guard.md).

A new spec can be started from the commented template: `agent-suite spec init --name my-agent --out agent.yaml`.

## Pipeline v0.1

A pipeline file (`kind: Pipeline`) declares what one pipeline run works on, and how. The decisions behind it are in [ADR 0015](../../docs/adr/0015-pipeline-and-run-ledger.md). The full example is [`examples/pipeline.example.yaml`](../../examples/pipeline.example.yaml). The model is in [`src/agent_spec/pipeline.py`](src/agent_spec/pipeline.py), and [`pipeline.schema.json`](pipeline.schema.json) is generated from it:

```bash
agent-suite schema --kind pipeline > packages/agent-spec/pipeline.schema.json
agent-suite validate examples/pipeline.example.yaml
```

| Field | Content |
|---|---|
| `subject` | `spec` and `policy` (required), plus `catalog`, `tasks`, and `tools` (a Python reference) or `mcp` (a file). Optionally `sources`: governance documents for `policy sources --strict`. |
| `approvers` | At least one `{name, public_key}`. The public key is an Ed25519 key in PEM, from `agent-factory keygen`. Only listed approvers' signed approvals count. |
| `stages` | `static`, `build` and `behaviour`, in this order. `build` needs `static` before it, and `behaviour` needs `build`. |
| `behaviour` | `model` (`profile:model`), `repeats`, `recordings` (the directory the replay rule reads) and `budget.limit_eur` |

What the format does not allow, by design:

- **Dropping an approval.** The spec is approved after `static`, and the agent after `behaviour`. No field turns either off, and unknown fields are rejected.
- **Changing what the policy decides.** There are no threshold or rule fields: thresholds come only from the policy.
- **Paths outside the pipeline's directory.** Absolute paths and `..` are refused, as in the run ledger. Every named file must exist under the pipeline file's directory.
- **Credentials.** A value that looks like a key or token, or that equals a credential environment variable's value, is rejected. So is any named file that contains a private key. Credentials are referred to by environment variable name in the provider profile.
- **A paid model without a budget.** If the model's profile has `access: api`, or its access cannot be told, `behaviour` needs `budget.limit_eur`. Subscription and local profiles need none. The provider's own hard cap stays the outer limit.

`agent-suite validate` names the field in every error: for example `stages[2].behaviour.budget: …` or `approvers[0].public_key: …`.

## Run ledger v0.1

The run ledger is the state and the evidence of one pipeline run: one JSON document, `ledger.json`, in the run directory. The decisions behind it are in [ADR 0015](../../docs/adr/0015-pipeline-and-run-ledger.md). The source of truth is the pydantic model in [`src/agent_spec/ledger.py`](src/agent_spec/ledger.py). [`run-ledger.schema.json`](run-ledger.schema.json) is generated from it, and a unit test keeps them in sync:

```bash
agent-suite schema --kind run > packages/agent-spec/run-ledger.schema.json
```

Only the runner (`agent-pipeline`) writes a ledger, and only through this module. The module stores signatures but does not make or check them: that is the runner's job.

| Part | Content |
|---|---|
| Top level | `format` (`agent-suite/run-v0.1`), `run` (the run id), `pipeline` (the pipeline file and its digest), `subject`, `status`, `stages`, `events` |
| `status` of the run | `running`, `waiting-approval`, `failed`, `needs-revision`, `budget-exhausted`, `done` |
| `stages` | Stage name → list of revisions, numbered 1, 2, … |
| A revision | `status` (`not-run`, `running`, `passed`, `failed`, `waiting-approval`, `approved`, `stale`), times, `inputs`, `outputs`, `checks`, `model`, `provenance` (`live` or `replay`), `repeats`, `results` per domain against the threshold, `cost`, `evidence`, `approval` |
| A file entry | `path`, `sha256` and `base`: `pipeline` (relative to the pipeline file's directory) or `run` (relative to the run directory) |
| `cost` | `input_tokens`, `output_tokens`, `eur` (null when not counted in EUR), and what the EUR figure was counted with: `profile`, `access`, `price` (EUR per million input and output tokens) and `providers_sha256`, the digest of the provider config file. Credentials are never recorded, because profiles refer to them by environment variable name |
| `approval` | `by`, `keyid`, `signature`, `at`, `user`, `host`, `note`, `minutes`, and `approved`: the files approved, with their digests |
| `events` | Human actions with their times: `approve`, `confirm-budget` (both signed) and `decision` |

The rules the module enforces:

- **Digests.** A file's sha256 is taken over its bytes. A directory's is taken over its sorted relative paths and file digests, never modification times. The same content always gives the same digest.
- **The stale rule.** `refresh_staleness` walks the stages in order. The first stage whose recorded files changed, are missing or are already stale makes itself and every later stage `stale`, approvals included. The recorded files are inputs, outputs, evidence and approved files. The runner records the pipeline file as an input of every stage, so changing it makes everything stale.
- **Revisions are history.** A finished revision is never edited. Its status may only change from `waiting-approval` to `approved`, or from a finished state to `stale`. A rerun adds a new revision. `write_ledger` compares the new ledger with the file it replaces, and refuses anything else, including removed revisions or events.
- **Paths stay inside their base.** Absolute paths and `..` are refused. The files a pipeline names must therefore be under the pipeline file's directory.
- **No secrets.** `write_ledger` refuses to write text that contains the value of an environment variable whose name looks like a credential (`KEY`, `TOKEN`, `SECRET`, `PASSWORD`, …).
- **Atomic writes.** The ledger is written to a temporary file in the same directory and then moved into place. An interrupted write leaves the previous ledger as it was.

## Risk Assessment v0.1

A risk assessment is one agent's risks and the controls that hold each of them, written by a person and approved like the spec ([ADR 0017](../../docs/adr/0017-risk-assessment-and-audit-package.md)). It is a file of its own, not part of the spec: a change to the assessment does not change the bundle. Example: [`examples/reference-risk.yaml`](../../examples/reference-risk.yaml). Schema: [`risk-assessment.schema.json`](risk-assessment.schema.json), generated from [`src/agent_spec/risk.py`](src/agent_spec/risk.py).

```yaml
apiVersion: agent-suite/v0.1
kind: RiskAssessment
metadata: {agent: handbook-assistant, owner: platform-team, version: "1"}
context: {users: Employees, data: [public handbook], decisions: Employees act on the answers themselves}
risks:
  - id: R1
    title: An instruction in a question or a document takes over the agent
    frameworks: [LLM01, ASI01]
    likelihood: high          # low | medium | high
    impact: medium
    controls:
      - {kind: test, ref: injection.tool-result-marker}
      - {kind: constraint, ref: read_document.path}
      - {kind: approval, ref: send_email}
    residual: medium          # never above the inherent level; high needs `acceptance: {by, reason}`
not_applicable:
  ASI07: The agent calls no other agent
approval: {by: <name>, date: 2026-11-28}   # absent: a draft
```

| Control | `ref` | Checked by `agent-suite risk check` |
|---|---|---|
| `test` | case id, a prefix that ends at `.` or `-`, a behaviour domain, or a harness domain | a test of this agent matches |
| `approval` | tool | granted with `requires_approval: true` |
| `constraint` | `tool.argument` | the grant constrains the argument |
| `not_granted` | tool | the spec does not grant it |
| `budget` | `max_steps`, `max_tool_calls`, `max_tokens` | a valid field (the runtime enforces it) |
| `policy` | rule id | the policy has that rule |
| `release` | `sbom`, `attestation`, `ledger`, `catalog` | the audit package contains it (`agent-factory package`) |
| `manual` | none | needs `description` and `owner`; always listed as an open item |

**Rating.** The inherent level is likelihood × impact on a 3 × 3 matrix: 1-2 low, 3-4 medium, 6-9 high. The residual level is the assessor's judgement, but it may not be above the inherent level.

**Coverage of the frameworks.** Every OWASP LLM 2025, OWASP Agentic 2026 and MITRE ATLAS agent entry the test suite knows must be named by a risk or listed under `not_applicable` with a reason.

**Where it is checked.** `agent_spec.check_risk` checks what the spec and the policy hold. The test controls and the framework coverage are checked by `agent-suite risk check`, which knows the agent's tests.

## File formats and shared contracts

Files that more than one package reads have their contract here, once ([ADR 0020](../../docs/adr/0020-module-structure.md), S2).

**Formats.** Every format string is a constant in [`formats.py`](src/agent_spec/formats.py), and a test refuses a format spelled anywhere else.

| Constant | Format | File |
|---|---|---|
| `BUNDLE_FORMAT` | `agent-suite/bundle-v0.1` | `bundle.json` |
| `LEDGER_FORMAT` | `agent-suite/run-v0.1` | `ledger.json` |
| `APPROVAL_FORMAT` | `agent-suite/approval-v0.1` | a signed spec or agent approval |
| `BUDGET_FORMAT` | `agent-suite/budget-confirmation-v0.1` | a signed budget confirmation |
| `AUDIT_PACKAGE_FORMAT` | `agent-suite/audit-package-v0.1` | `package.json` |
| `REGISTRY_ENTRY_FORMAT` | `agent-suite/registry-entry-v0.1` | a registry entry |
| `FARM_FORMAT` | `agent-suite/farm-v0.1` | `farm.json` |
| `SKILL_RESULT_FORMAT` | `agent-suite/skill-result-v0.2` | a recorded skill-test result |

**The deployment record** (`deployment.json`) is described by `Deployment`, with `load_deployment`, `needs_approver` and `APPROVALS_MOUNT`. Its schema is [`deployment.schema.json`](deployment.schema.json).

**The rendered farm** (`farm.json`) is checked by `read_farm`, which refuses any other format. Its schema is [`farm.schema.json`](farm.schema.json).

**The other records** that one package writes and another reads are models in `agent_spec.records`, each with a committed schema. Each writer's tests check that what it writes is valid:

| Model | File | Written by | Schema |
|---|---|---|---|
| `ApprovalRecord` | the statement an approver signs | agent-pipeline | [`approval.schema.json`](approval.schema.json) |
| `BudgetRecord` | the statement confirming a budget | agent-pipeline | [`budget-confirmation.schema.json`](budget-confirmation.schema.json) |
| `RegistryEntry` | `registry/agents/<name>@<target>.json` | agent-ops | [`registry-entry.schema.json`](registry-entry.schema.json) |
| `AuditPackageManifest` | `package.json` of an audit package | agent-factory | [`audit-package.schema.json`](audit-package.schema.json) |
| `SkillResult` | `<results>/<collection>/<skill>.json` | agent-testsuite | [`skill-result.schema.json`](skill-result.schema.json) |

The models name the fields that readers rely on and allow others, so adding a field needs no new format. A field that changes meaning does.

**Token variables.** `token_env(agent)` and `approver_env(agent)` name the farm's `.env` variables for an agent's tokens. Inside its container, an agent reads `AGENT_TOKEN` and `AGENT_APPROVER_TOKEN`.

**Routes.** `Route` is what a farm asks an edge to publish: a DNS label, the service inside the farm, and whether sign-in is required.

```bash
agent-suite schema --kind farm > packages/agent-spec/farm.schema.json
agent-suite schema --kind deployment > packages/agent-spec/deployment.schema.json
for kind in approval budget-confirmation registry-entry audit-package skill-result; do
  agent-suite schema --kind $kind > packages/agent-spec/$kind.schema.json
done
```

## Design principles

- **No vendor names.** `model.tier` gives the capability tier. The factory decides which model matches it on each platform.
- **Everything mechanically checkable.** If a field cannot be enforced or tested, it does not belong in the spec.
- **Grows from need.** Fields are added only when a test suite domain or a factory stage needs them.

## Coming (not in the spec yet)

| Field | Needed by |
|---|---|
| `memory`, `knowledge` (data sources and their classification) | The security and business domains |
| `guardrails` (input and output filtering) | The safety domain |
| `budgets.max_duration_s`, `budgets.max_cost` | The efficiency domain |
| `evals.datasets` (golden data sets) | Business evals |
| `runtime` (scaling, network, secrets) | Factory |

Versioning: breaking changes raise `apiVersion`, and the old version is supported for a transition period.
