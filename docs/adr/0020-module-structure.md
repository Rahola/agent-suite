# ADR 0020: Module structure: operations out of the factory, infrastructure as its own layer, public APIs only

Status: **proposed** (29 Nov 2026), issue #56. It needs the maintainer's approval before it is accepted. The plan, the evidence and the reviewers' findings are in [the refactoring plan](../design/refactoring-plan.md).

## Context

The package boundaries hold, as `tests/test_architecture.py` enforces them, but the structure has drifted in three ways.

**`agent-factory` does three jobs.**

1. The release chain: build, image, SBOM, attestation, ledger release check and audit package.
2. Deployment targets: Compose and Cloud Run.
3. Operating several agents: the farm, the registry, the portal, the skill catalog and the client for approving held calls.

`farm.py` alone mixes configuration, Compose, Cloudflare Terraform, systemd, the portal, the scheduled check and the studio's service.

**Infrastructure is tied to one use.** The Cloudflare Tunnel and Access configuration and its Terraform module live inside the farm code, and the Terraform modules are package data of `agent-factory`. Cloudflare will be wanted in other cases too, and a Terraform module should be usable without agent-suite.

**Packages reach into each other's internals.**

- **Studio.** `agent-studio` imports five internal modules of `agent-pipeline`, because the pipeline exports no API.
- **Farm.** It knows the studio by name (image, `STUDIO_*` variables, volumes, Terraform output), so a dependency runs backwards by convention.
- **Implicit contracts.** `farm.json` and the token naming are read without a declared contract.

## Decision

1. **Operations move to a new package, `agent-ops`.** The name is open in the plan, with `agent-farm` as the alternative.
   - **Contents:** the farm, the registry and portal, the skill catalog, and the held-call approvals client.
   - **What stays in `agent-factory`:** the release chain and the deployment targets.
   - **The farm module is split** into configuration, Compose, edge, systemd and the scheduled check.
2. **Infrastructure is its own layer.**
   - **Terraform modules** live under `infra/terraform/`. They carry no agent-suite concepts, and each has its own README and `terraform validate` in CI:
     - `cloudflare-access-tunnel`: routes, allowed users, tunnel token, URLs and audience tags;
     - `cloud-run-service`.
   - **Resource addresses stay the same.** A renamed address would make Terraform recreate an existing tunnel and issue a new token, so moves keep the addresses or document the `terraform state mv` lines.
   - **Rendered projects keep copying the module** from package data, so `terraform init` works offline. Releases are tagged so that other projects can reference the module by version.
   - **Cloudflare configuration** (account, zone, team, who is allowed) is a model of its own behind an **edge** interface. The farm asks the edge for routes and does not know which edge it is, and the studio's Access check reads its settings from the same model. Another edge (Caddy with OIDC, Tailscale) is then one more implementation.
3. **Public APIs only.**
   - `agent_pipeline`, `agent_factory` and `agent_ops` declare what other packages may use, in `__init__`.
   - `tests/test_architecture.py` gets a second rule: across packages, only names exported at the package's top level may be imported. Today only package-to-package direction is checked.
4. **Contracts are declared in `agent-spec`, like the others:**
   - the rendered farm (`farm.json`), with a schema and a format check when it is read;
   - the variable naming for agents' tokens;
   - the edge's route description.
5. **The farm runs generic extra services.** Each has a hostname, an image, volumes, the variables it is given and its own Access application. The studio becomes one such service, so `agent-ops` has no studio-specific code.
6. **Behaviour does not change.**
   - **Commands.** `agent-factory farm …`, `registry …`, `approvals …` and `skills …` keep working as aliases for two minor releases. They print a deprecation line on stderr and keep the same exit codes.
   - **Rendered output.** Rendered farms stay byte-for-byte the same, apart from the Terraform module's source path, which the plan checks.
   - **Steps.** Each step of the plan is its own PR with the whole test suite green.

## Consequences

- **Each part can be read alone.** `agent-factory` is again "spec to released image". Operating agents is one package, and infrastructure is reusable outside it.
- **The public API is a commitment.** A change to an exported name needs the same care as a change to a file format.
- **The move itself is a risk.** It touches many files, and import paths change for anyone using the libraries directly. The aliases and the step-by-step plan limit this, and the tests are the regression net.

## Alternatives considered

- **Keep one factory package and only split `farm.py`.** Rejected: it leaves operations and the release chain together, and the studio keeps importing internals.
- **One package per concern** (registry, portal, farm, edge each). Deferred: more packages than people. The edge may become its own package if it is used outside agent-suite; the plan lists this as an open question.
- **Terraform modules in a separate repository.** Deferred: one repository keeps the CI simple. `infra/` is laid out so that it can be lifted out unchanged.
