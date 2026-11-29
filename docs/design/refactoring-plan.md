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

**Vibe's answers** (review on #57, branch `ccr-1759e2ce-kwtod4`; baseline 647 tests + `tools/pipeline_e2e.py` green before reviewing):

1. **The package name: `agent-ops`.** What moves is the farm, the registry and portal, the skill catalog and the approvals client — operating deployed agents, not only the farm. `agent-farm` would undersell the contents and age badly if the registry and portal stay.
2. **The edge: not its own package yet.** What must be usable outside agent-suite is the Terraform module and its variable contract, which S3 puts in `infra/terraform/` (no Python needed). The Python edge is consumed only by `agent-ops` until a second user appears: keep it as `agent_ops.edge` with the Cloudflare implementation, and promote to `agent-edge` when a second implementation lands.
3. **Rendered projects get the module by copying installed package data — the status quo.** `farm.py:370-373` already copies the module into the rendered project and pins `source = "./modules/cloudflare-tunnel"` (`farm.py:350`); copying works offline, pins exactly, and keeps the rendered `main.tf` byte-identical. Canonical files in `infra/terraform/`, force-included in the `agent-ops` wheel; publish a git tag per release so outside users may instead use `git::…?ref=vX` (needs network at `terraform init`).
4. **The aliases: two minor releases, with a deprecation line on stderr, exit code unchanged.** The old commands are used in CI (`.github/workflows/ci.yml:72-99`), in the systemd timer the farm renders, and in docs and skills; one release is too abrupt at 0.x.
5. **The signing module: `agent_factory.signing`, exported at top level.** The allowed directions already let `agent-pipeline` and `agent-studio` import the factory, and `agent-spec` stays crypto-free (ADR 0015), so a separate package adds a dependency edge for no boundary gain. Note `agent_pipeline/signing.py:19-25` is already a facade over `attest` and `ledger` — after S4 there should be one exported place, not two import paths.

## 5. Reviewers' findings

*For the reviewers (Vibe, the maintainer) to add their own findings here: what the plan misses, what it gets wrong, and what they would do differently. Each finding should have its evidence, as in section 1. A finding accepted here changes the steps above in the same PR.*

| # | By | Finding | Evidence | Proposed change |
|---|---|---|---|---|
| V1 | Vibe | F4's CI evidence is wrong: CI never runs terraform on `packages/agent-factory/src/…`; the `terraform` job validates the **rendered** copies | `.github/workflows/ci.yml:106-137`: `working-directory: deploy/cloudrun` and `cd deploy/farm/cloudflare`; no CI step references `packages/…`; `grep -rln "terraform validate"` outside docs finds only `ci.yml` | S3: add a CI step that runs `terraform fmt -check` + `validate` on `infra/terraform/` itself, or correct F4 to say CI covers the modules via the rendered copy |
| V2 | Vibe | §1 "what holds" overclaims the private-name rule: nothing enforces it, and it already fails twice | `packages/agent-factory/src/agent_factory/build.py:21` `from agent_testsuite import __version__`; `packages/agent-factory/tests/test_factory.py` imports `agent_testsuite.http_target._call` (grep of `tests/ packages/*/tests/ tools/`); `tests/test_architecture.py` (58 lines) scans only `packages/*/src` and only checks direction | S1's new rule must state its scope: propose "only names in `__all__`, enforced for `src/`, `tests/` and `tools/`", and say whether dunder names like `__version__` count as private |
| V3 | Vibe | The plan's size story misses the two largest modules in the repo: `agent_testsuite/cli.py` (615 lines, 11 commands — including the whole spec/policy/catalog/risk file CLI; `agent_spec` has no CLI of its own) and `agent_studio/app.py` (625 lines) | `wc -l packages/*/src/*/cli.py packages/*/src/*/app.py` → 615/625/523; `packages/agent-testsuite/src/agent_testsuite/cli.py:490-569` (`validate`, `schema`, `lint`, `spec`, `catalog`, `policy`, `risk`, `test`, `run`, `compare`, `skill-test`); `ls packages/agent-spec/src/agent_spec/` shows no `cli.py` | Out of scope for S1–S7, but say so explicitly; S5 must not grow `agent_factory/cli.py` — the new `agent-ops` CLI is its own entry point |
| V4 | Vibe | The deployment-record contract has no home in §2/§3: `Deployment`, `describe_deployment`, `needs_approver`, `APPROVALS_MOUNT`, `FARM` live in `agent_factory/deploy.py` and are used by farm, the CLI, compose and registry | `deploy.py:33-61`; imported at `farm.py:32`, `cli.py:16`, `targets/compose.py:38`; `registry.py:35` reads the deployment record | S2: put the deployment record in `agent-spec` (it is the `deployment.json` / `farm.json` file contract); S5 then imports it from `agent_spec`, not from factory internals |
| V5 | Vibe | §1's versioned-format list is incomplete, and one format constant is defined twice across a package boundary | `agent_factory/skills_portal.py:29` `RESULT_FORMAT = "agent-suite/skill-result-v0.2"` and `agent_testsuite/skilltest.py:39` `FORMAT = "agent-suite/skill-result-v0.2"`; also `agent-pipeline/src/agent_pipeline/approvals.py:40-41` (`approval-v0.1`, `budget-confirmation-v0.1`); `farm.json`'s format is checked by `farm.check` (`farm.py:522`) but not by the studio (`agent_studio/agents.py:52`) | S2: move all format constants and schemas into `agent_spec` (like `ledger_json_schema`), including `farm.json`; the studio refuses an unknown format (already S2's check) |
| V6 | Vibe | F9's list of repeated HTTP clients is incomplete | `urlopen` sites: listed `deploy.py:129`, `approvals.py:18`, `agents.py:77,129`, `http_target.py:51`; **missing** `agent_studio/access.py:32` (`_fetch`, fetches the Cloudflare JWKS) and `agent_factory/deploy.py:171` (the Cloud Run run POST); `agent_providers/openai_compat.py:30` is a provider API call, a different kind | S7: one helper per package for internal JSON APIs plus the JWKS fetch; provider API clients stay as they are |
| V7 | Vibe | Same duplication as F9 but for HTML: two page shells in one package | `registry.portal` builds its own frame and `STYLE` (`registry.py:144-159`) and lazily imports the other shell at `registry.py:152`; `skills_portal.shell` is a second frame with its own `STYLE` (`skills_portal.py:110-124`) | S7: one `shell` in the package (in `agent-ops` after S5) |
| V8 | Vibe | The Cloudflare module already carries agent-suite concepts, and renaming **resource addresses** inside it is not behaviour-neutral for existing deployments (terraform would destroy/recreate the tunnel, issuing a new token) | `terraform/cloudflare-tunnel/main.tf`: resources `…_cloudflared.farm`, comment "A Cloudflare Tunnel into the farm"; `outputs.tf` `aud_tags` documented for "services that check the Access JWT themselves" (the studio) | S3: rename the module directory, variables and outputs; keep resource addresses stable, or document `terraform state mv` in the module README; S3's check "rendered `main.tf` unchanged apart from the source" does not cover this — add a check that resource addresses are unchanged |
| V9 | Vibe | How a rendered project gets the module today: by **copying package data**, and hatchling ships `terraform/` in the wheel automatically | `farm.py:350` `source = "./modules/cloudflare-tunnel"` + copy loop `farm.py:370-373`; same in `targets/cloudrun.py:120-125`; `packages/agent-factory/pyproject.toml` `[tool.hatch.build.targets.wheel] packages = ["src/agent_factory"]` includes `terraform/` | S3: canonical files in `infra/terraform/`, force-included in the `agent-ops` wheel, render keeps copying (offline init, byte-identical rendered output); publish a tag per release for optional `git::…?ref=` use — see §4 answer 3 |
| V10 | Vibe | The move's checklist is not enumerated anywhere: tests, tools, CI and docs tied to current paths | tests: `packages/agent-factory/tests/test_farm.py:8`, `test_registry.py:6`, `test_skills_portal.py:8`, `test_attest.py:10`, `test_package.py:10`; tools: `tools/pipeline_e2e.py:184` (`agent_factory.attest`) plus `agent_pipeline.signing`/`cli`; `tests/test_pipeline_e2e.py` (`agent_factory.build`); CI: `.github/workflows/ci.yml:72-99` (farm/registry/approvals commands), `:132-137` (terraform job); `requirements-dev.txt`; `tests/test_architecture.py:12-35` (`PACKAGES`/`ALLOWED`); docs: `docs/architecture.md:48,89,114,143,164,202,325,346,416,432`, `README.md:13,30`, `docs/README.md:48,63,69`, `docs/design/portal/README.md:5`, `docs/c4.md`, `docs/user-guide.md`, `docs/use-cases.md`, `docs/server-setup.md`, `docs/roadmap.md`, `skills/` | S5 "touches": add this list; the aliases keep the CI commands green until they are removed |
| V11 | Vibe | S5 is too big for one PR: new package + pyproject + requirements + architecture test, four moved modules, a 530-line module split five ways, a new CLI with aliases, studio imports, CI job, docs and C4 | `farm.py` is 530 lines with `load:88`, `_agent_service:231`, `compose:264`, `_terraform:317`, `_systemd:377`, `render:406`, `_tool_servers:450`, `_skills:476`, `_write_portal:499`, `check:515`; `cli.py` already 523 lines | Split S5: **S5a** create `agent-ops`, move `registry`/`skills_portal`/`approvals`, re-export from `agent_factory` (check: their tests with import updates + architecture test); **S5b** split `farm.py` into `config`/`compose`/`edge`/`systemd`/`check` *inside* `agent_factory` (check: `test_farm.py` unchanged); **S5c** move the farm to `agent-ops`, Cloudflare behind `Edge`, studio via top-level imports (check: rendered farm byte-identical, CI farm job); **S5d** `agent-ops` CLI + deprecation aliases + docs/C4. Each PR green |
| V12 | Vibe | The `Edge` protocol does not yet fit a second edge: `identity()` needs values that exist only after apply (the Cloudflare audience tag comes from `terraform output`), and `routes()` assumes IaC files | `farm.py:284` `STUDIO_ACCESS_AUD` from `terraform -chdir=cloudflare output -raw studio_aud`; `agent_studio/access.py:44-47` `AccessVerifier(team, audience)`; §2 `routes()` docstring "files to write: the IaC module call" | S2/S5: give the edge access to its rendered outputs — `identity(settings, outputs)` or a documented env channel — and add a second fake edge (e.g. a Caddy-file edge) to the schema/architecture tests so the protocol is proven generic |
