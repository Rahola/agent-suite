# Refactoring plan: module structure (ADR 0020)

This plan is for review before any code moves. It has five parts:

1. what the code looks like now, with evidence;
2. the target structure;
3. the steps;
4. the questions still open;
5. a section for the reviewers' own findings.

The decision it serves is [ADR 0020](../adr/0020-module-structure.md), which is **proposed**.

**Ground rules for every step:**

- **No behaviour change.** The full test suite (647 tests on 29 Nov 2026) and `tools/pipeline_e2e.py` stay green.
- **Docs move with the code.** Diagrams and docs change in the same PR as the code they describe (AGENTS.md).
- **Nothing is loosened to make a move easier**: no check, no test, no rule.

## 1. Where we are (29 Nov 2026)

### What holds

- **One-way package boundaries.** `tests/test_architecture.py` enforces them, and no package imports another package's private (`_`-prefixed) names.
- **The studio is optional.** Nothing imports it, and removing it breaks no other package.
- **Versioned file formats:**
  - bundle `agent-suite/bundle-v0.1`;
  - run ledger `agent-suite/run-v0.1`;
  - audit package `agent-suite/audit-package-v0.1`;
  - registry entry `agent-suite/registry-entry-v0.1`;
  - rendered farm `agent-suite/farm-v0.1`.

### What has drifted

| # | Finding | Evidence |
|---|---|---|
| F1 | **`agent-factory` does three jobs**: the release chain, deployment targets, and operating a farm | `agent_factory/` holds `build`, `image`, `attest`, `ledger`, `package` (release); `deploy`, `targets/` (deployment); `farm`, `registry`, `skills_portal`, `approvals` (operations) |
| F2 | **`farm.py` mixes seven concerns** (530 lines) | `load` (configuration and validation), `compose`, `_agent_service`, `_terraform` (Cloudflare), `_systemd`, `_write_portal`, `check`, plus the studio's service |
| F3 | **Cloudflare is tied to the farm** | The Cloudflare settings are validated inside `farm.load`, and `_terraform` writes the module call. The module ships as package data of `agent-factory` (`agent_factory/terraform/cloudflare-tunnel`), so another project cannot use it without installing agent-suite |
| F4 | **Terraform modules are package data of the factory** | `resources.files("agent_factory").joinpath("terraform/…")` in `farm.py` and `targets/cloudrun.py`; CI validates them under `packages/agent-factory/src/…` |
| F5 | **The studio imports internals** | `agent_studio` imports `agent_pipeline.runner`, `.approvals`, `.status`, `.signing` and `.behaviour`; `agent_factory.farm`, `.registry`, `.package` and `.attest`; `agent_testsuite.gate` and `.behavior`. `agent_pipeline/__init__.py` exports nothing |
| F6 | **The farm knows the studio** | `farm.py` writes the studio's image name, the `STUDIO_*` variables, its volumes and the Terraform `studio_aud` output |
| F7 | **Implicit contracts** | The studio reads `farm.json` without checking its `format`. `AGENT_TOKEN_<NAME>` and `AGENT_APPROVER_TOKEN_<NAME>` are defined only in `farm.py` |
| F8 | **Signing primitives live in the factory but are shared** | DSSE `sign_envelope` and `verify_envelope` and Ed25519 key loading are in `agent_factory.attest`; `agent-pipeline` imports them for ledgers and approvals, and `agent-studio` imports them for key ids. `attest.py` has a second DSSE check, `verify`, next to `verify_envelope` |
| F9 | **Small HTTP JSON clients repeated** | `agent_factory.deploy._get`, `agent_factory.approvals._call`, `agent_studio.agents.Farm._call` and `decide`, `agent_testsuite.http_target` |

## 2. Where we go

```mermaid
flowchart BT
    spec[agent-spec<br/>contracts: spec, policy, catalog, ledger,<br/>pipeline, risk, farm.json, edge routes]
    runtime[agent-runtime]
    providers[agent-providers]
    testsuite[agent-testsuite]
    factory[agent-factory<br/>build, image, SBOM, attest,<br/>release check, audit package,<br/>targets: compose, cloudrun]
    pipeline[agent-pipeline]
    ops[agent-ops<br/>farm, registry, portal, skill catalog,<br/>approvals client, edge interface]
    studio[agent-studio]
    infra[infra/terraform<br/>cloudflare-access-tunnel, cloud-run-service<br/>no agent-suite concepts]

    runtime --> spec
    providers --> spec
    testsuite --> spec
    factory --> spec & testsuite
    pipeline --> spec & testsuite & factory
    ops --> spec & factory
    studio -->|public APIs only| pipeline & factory & ops & testsuite & providers
    factory -. renders a module call .-> infra
    ops -. edge renders a module call .-> infra
```

| Package or folder | Responsibility | May import |
|---|---|---|
| `agent-factory` | From a spec to a released image: build, image, SBOM, attestation, ledger release check, audit package; deployment targets Compose and Cloud Run | `agent-spec`, `agent-testsuite` |
| `agent-ops` (new) | Operating deployed agents: the farm, the registry and portal, the skill catalog, the approvals client, the edge interface with its Cloudflare implementation | `agent-spec`, `agent-factory` |
| `infra/terraform/` (new) | Terraform modules with their own README and CI validation, usable without agent-suite | none (not Python) |
| `agent-studio` | The UI; uses **only** names exported at the top level of the other packages | as today, with the rule of decision 3 |

**The edge interface:**

```python
class Edge(Protocol):
    def validate(self, settings: dict) -> list[str]: ...                      # e.g. Cloudflare: account, zone, team, allow
    def routes(self, routes: list[Route]) -> dict[str, str]: ...              # files to write: the IaC module call
    def env_example(self) -> list[str]: ...                                   # what the operator fills in
    def identity(self, settings: dict) -> "IdentityCheck": ...               # how a service behind it checks the user
```

`Route` is the contract from decision 4: a hostname label, an internal service URL, and whether the route needs sign-in. The studio's Access check (`agent_studio/access.py`) becomes `identity()` of the Cloudflare edge, so another edge comes with its own check.

## 3. Steps (one PR each, all green)

| # | Step | Touches | Risk | Check |
|---|---|---|---|---|
| S1 | **Public APIs.** Export what others use from `agent_pipeline`, `agent_factory` (and later `agent_ops`). Add the architecture rule: across packages, top-level names only | `__init__.py` files; studio imports; `tests/test_architecture.py` | low | new architecture test; whole suite |
| S2 | **Contracts in `agent-spec`.** A `farm.json` schema with a format check when read; the token naming helpers; the `Route` model | `agent_spec/farm.py` (new); farm and studio use it | low | schema test like the other contracts; the studio refuses an unknown format |
| S3 | **`infra/terraform/`.** Move both modules, rename them generically, give each a README. Decide how a rendered farm or Cloud Run deployment gets the module (copied from installed package data, or referenced by a versioned source) | `infra/`; `farm._terraform`; `targets/cloudrun.py`; CI terraform job | medium | `terraform fmt` and `validate` on the new paths; rendered `main.tf` the same apart from the module source |
| S4 | **Signing primitives in one place.** DSSE sign and verify, key loading and key ids in one module (`agent_factory.signing`, exported); remove the duplicate `attest.verify` | `attest.py`; pipeline and studio imports | low | existing signing, attestation and ledger tests |
| S5 | **`agent-ops`.** Move `farm`, `registry`, `skills_portal` and `approvals`; split `farm.py` into `config`, `compose`, `systemd`, `check`; Cloudflare behind `Edge`. New command `agent-ops`; `agent-factory farm/registry/skills/approvals` become aliases that say so | new package; factory CLI; studio; docs, C4, use cases | **high** | farm, registry, portal and approvals tests unchanged apart from imports; CI farm job; rendered farm identical |
| S6 | **Generic extra services in the farm.** The studio is declared as a service, and the studio-specific code leaves `agent-ops` | `agent-ops` compose and edge; studio README; farm example | medium | studio farm test rewritten as a generic-service test, plus one for the studio as configured |
| S7 | **Small cleanups.** One HTTP JSON helper per package (F9); README and docs pass | several | low | whole suite |

**Order.** S1, S2 and S4 first: they make the move safe. S3 can run in parallel with them. S5 is the big one, and S6 follows it.

## 4. Open questions

1. **The package name.** `agent-ops` (operating agents, including approvals) or `agent-farm` (narrower)? The plan uses `agent-ops`.
2. **The edge as its own package.** Is it its own package (`agent-edge`) from the start, since Cloudflare will be used outside agent-suite? Or a module of `agent-ops` until a second user appears?
3. **How a rendered project gets a Terraform module.** Copy it from installed package data, as today, or reference a versioned source (`git::…?ref=vX`)? Copying works offline and pins exactly; a source reference keeps one copy.
4. **The aliases.** Keep the old commands for one minor version or two? Should they print a deprecation line on stderr?
5. **The signing module.** Is it `agent_factory.signing`, or its own small package, since the pipeline, the factory and the studio all use it and `agent-spec` must stay free of cryptography (ADR 0015)?
6. **Anything the reviewers find** that should change the order or the scope (section 5).

## 5. Reviewers' findings

*For the reviewers (Vibe, the maintainer) to add their own findings here: what the plan misses, what it gets wrong, and what they would do differently. Each finding should have its evidence, as in section 1. A finding accepted here changes the steps above in the same PR.*

| # | By | Finding | Evidence | Proposed change |
|---|---|---|---|---|
| | | | | |
