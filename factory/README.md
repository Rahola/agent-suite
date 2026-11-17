# Agent Factory

**Status: all three stages are implemented in the [`agent-factory`](../packages/agent-factory/README.md) package. Deployment targets: local Docker Compose, an agent farm behind Cloudflare and Google Cloud Run. Signed releases and the registry and portal are included too.**

The factory takes an agent from a need to a running agent so that a person approves the spec and everything else is automatic.

## Three separate stages

The factory has three stages. Between the stages travels an artefact that is their only shared interface, so every stage can be replaced or developed without touching the others.

| Stage | Input | Output | Replaceable |
|---|---|---|---|
| 1. Building the agent | Agent Spec, [Policy](../packages/agent-spec/README.md#organisation-policy-v01), tool catalog, tasks | **Agent bundle:** spec, pinned versions, tasks, test report and digests. No container. | The design method: skill `agent-spec-from-need` (implemented) or by hand |
| 2. Containerisation | Agent bundle + runtime | **OCI image**, signed, with a bill of materials | The runtime: our own loop now, another framework later |
| 3. Deployment | Image + platform-neutral deployment description | **A running agent** and a registry entry | The target platform |

The agent bundle knows nothing about containers, and the image knows nothing about the platform.

### A quality gate after every stage

| After stage | What runs | Why |
|---|---|---|
| Building the agent | `agent-suite lint` and the harness tests | Fast and free; stops a spec that breaks the rules before building |
| Containerisation | The same test suite against the container | Tests what is released, not a development version |
| Deployment | Smoke test and behaviour tests in a test environment | Makes sure the platform's settings (network, identity, models) work |

The same image goes to production by digest. A deployment refuses an image that does not come with a passed report for the same spec digest.

## Packaging: OCI image

The agent is packaged as an OCI image (Open Container Initiative). It is the open standard for containers: the same format Docker produces and that Kubernetes, Cloud Run, Azure Container Apps and other container platforms run.

- **One artefact for all targets.** A local server and the cloud run the same image.
- **Content-addressed.** The image has a digest. What was tested is provably what runs.
- **Layered.** The shared runtime is the base layer and the agent a thin layer on top. A security update of the runtime is made once, and the agents' images are rebuilt on top of it.
- **Signable.** A signature, a bill of materials (SBOM) and a test report are attached to the image. A deployment can require them.
- **A registry as the distribution channel.** Images are stored in a container registry (the cloud's own, GitHub's or self-hosted).

## Target platforms

The pipeline is developed one target at a time, against the target's own adapter. Targets are adapters behind the same interface.

| Target | Use | Implementation | Status |
|---|---|---|---|
| Local server (Docker Compose) | Development and test use | Compose file | Implemented |
| Agent farm (Compose + Cloudflare) | Several agents on your own server, published behind sign-in | Compose project + Terraform module (tunnel, DNS, Access) | Implemented; validated, not run against a real Cloudflare account |
| Google Cloud Run | Lightweight cloud hosting that scales to zero | Terraform module | Implemented; validated, not run against a real project |
| Kubernetes | Platform-independent, your own or a cloud cluster | Terraform module + Helm | Next |
| Azure (Container Apps) | Azure environments | Terraform module | Later |
| Managed agent platforms (Google, Azure) | The platforms' own agent services | A separate adapter type, see below | To be studied |

**IaC is Terraform.** Every target has a module with the same interface. Changing the platform is changing the module, not the spec:

```hcl
module "agent" {
  source = "./modules/<target>"   # e.g. cloud-run, kubernetes, azure-container-apps

  name       = "handbook-assistant"
  image      = "registry.example.com/agents/handbook-assistant@sha256:..."
  principal  = "svc-handbook-assistant"
  model_tier = "balanced"
  tools      = ["search_documents", "read_document", "send_email"]
  budgets    = { max_steps = 8, max_tool_calls = 12, max_tokens = 40000 }
}
```

**Managed agent platforms are a different thing from container platforms.** They usually run the agent loop themselves and expect the agent in their own format, not as a ready container. Then our runtime and its enforcement layer are not involved, and the spec's limits must be expressed in the platform's own concepts. The test suite still works, because it tests the agent from the outside. Before building an adapter, each platform's current offering and APIs must be checked.

## Runtime seams

| Seam | Standard | In practice |
|---|---|---|
| Model | `ModelProvider` interface (`agent-spec`), `model.tier` in the spec | Model access through a gateway: API keys are not in the agent's container, and changing the model does not need a new image |
| Tools | MCP | Tools as separate services (implemented). The runtime connects to the configured servers, and enforcement lets through only the calls the spec grants. |
| Observability | OpenTelemetry GenAI | OTLP export to the platform's collector |
| Runtime | OCI image | A Terraform module per target |

## The spec's permissions in the infrastructure

The test suite makes sure the runtime denies forbidden calls. The factory's job is to build a second layer under it: the agent's identity has no infrastructure-level right to anything the spec does not grant.

| Part of the spec | Application layer (implemented) | Infrastructure layer (factory) |
|---|---|---|
| `tools[]` | `PolicyEnforcer` denies what is not granted | Only the granted MCP servers are connected |
| `tools[].allow` | Arguments are checked before the call | An IAM policy limits the resources with the same patterns |
| `requires_approval` | The call is denied without an approver | An approval service to which the agent has no write access |
| `budgets` | The loop stops | Quotas and timeouts on the platform |

## Scope of the first version

- **One kind of agent:** a tool agent that reads data sources (like the reference agent).
- **One target at a time.** First local Compose, then Cloud Run. Platform independence is proven only when the same image runs on two targets without changes.
- **Generation from templates.** Free-form code generation comes later if templates are not enough.

## Open decisions

| Decision | Options | When to decide |
|---|---|---|
| The first cloud target | Cloud Run (proposal), Kubernetes, Azure Container Apps | Before the deployment stage's second target |
| Support for managed agent platforms | An adapter type of their own, or none | When the container targets work |
| A gateway in front of the agents | Off-the-shelf technology (Cloudflare Access, a cloud API gateway). The registry and portal are implemented, see the [idea](../docs/ideas/agent-portal.md). | When agents are published outside the organisation |
| Identity between agents | Workload identity (SPIFFE), OAuth delegation | Before multi-agent support |
| Where the spec registry lives | A Git repository, a separate service | Before stage 5 |
| Implementing the approval service | Pull request, a separate work queue | Before tools with `requires_approval` are used in production |

Decisions are recorded in [docs/adr](../docs/adr).
