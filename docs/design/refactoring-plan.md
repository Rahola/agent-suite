# Refactoring plan: module structure (ADR 0020)

This plan is for review before any code moves. It has five parts:

1. what the code looks like now, with evidence;
2. the target structure;
3. the steps;
4. the questions still open;
5. a section for the reviewers' own findings.

The decision it serves is [ADR 0020](../adr/0020-module-structure.md), which is **accepted**.

**Ground rules for every step:**

- **No behaviour change.** The full test suite (647 tests on 29 Nov 2026) and `tools/pipeline_e2e.py` stay green.
- **Docs move with the code.** Diagrams and docs change in the same PR as the code they describe (AGENTS.md).
- **Nothing is loosened to make a move easier**: no check, no test, no rule.

## 1. Where we are (29 Nov 2026)

### What holds

- **One-way package boundaries.** `tests/test_architecture.py` enforces them, but only the direction, and only in `src/`. The rule "no private names across packages" is not enforced and is already broken twice (V2): `agent_factory/build.py:21` imports `agent_testsuite.__version__`, and a factory test imports `agent_testsuite.http_target._call`.
- **The studio is optional.** Nothing imports it, and removing it breaks no other package.
- **Versioned file formats:**
  - bundle `agent-suite/bundle-v0.1`;
  - run ledger `agent-suite/run-v0.1`;
  - audit package `agent-suite/audit-package-v0.1`;
  - registry entry `agent-suite/registry-entry-v0.1`;
  - rendered farm `agent-suite/farm-v0.1`;
  - signed approval and budget confirmation `approval-v0.1`, `budget-confirmation-v0.1` (`agent_pipeline/approvals.py:40-41`);
  - skill result `agent-suite/skill-result-v0.2`, **defined twice across a boundary** (`skills_portal.py:29`, `skilltest.py:39`; V5).

### What has drifted

| # | Finding | Evidence |
|---|---|---|
| F1 | **`agent-factory` does three jobs**: the release chain, deployment targets, and operating a farm | `agent_factory/` holds `build`, `image`, `attest`, `ledger`, `package` (release); `deploy`, `targets/` (deployment); `farm`, `registry`, `skills_portal`, `approvals` (operations) |
| F2 | **`farm.py` mixes seven concerns** (530 lines) | `load` (configuration and validation), `compose`, `_agent_service`, `_terraform` (Cloudflare), `_systemd`, `_write_portal`, `check`, plus the studio's service |
| F3 | **Cloudflare is tied to the farm** | The Cloudflare settings are validated inside `farm.load`, and `_terraform` writes the module call. The module ships as package data of `agent-factory` (`agent_factory/terraform/cloudflare-tunnel`), so another project cannot use it without installing agent-suite |
| F4 | **Terraform modules are package data of the factory** | `resources.files("agent_factory").joinpath("terraform/…")` in `farm.py:370` and `targets/cloudrun.py:120`, copied into every rendered project. CI does **not** validate the modules themselves, only the rendered copies in `deploy/cloudrun` and `deploy/farm/cloudflare` (`ci.yml:106-137`; corrected by V1) |
| F5 | **The studio imports internals** | `agent_studio` imports `agent_pipeline.runner`, `.approvals`, `.status`, `.signing` and `.behaviour`; `agent_factory.farm`, `.registry`, `.package` and `.attest`; `agent_testsuite.gate` and `.behavior`. `agent_pipeline/__init__.py` exports nothing |
| F6 | **The farm knows the studio** | `farm.py` writes the studio's image name, the `STUDIO_*` variables, its volumes and the Terraform `studio_aud` output |
| F7 | **Implicit contracts** | The studio reads `farm.json` without checking its `format` (`agents.py:52`), while `farm.check` does (`farm.py:522`). `AGENT_TOKEN_<NAME>` and `AGENT_APPROVER_TOKEN_<NAME>` are defined only in `farm.py:64-69`. The deployment record (`Deployment`, `describe_deployment`, `needs_approver`, `APPROVALS_MOUNT`, `FARM` in `deploy.py:33-61`) is a file contract used by the farm, the CLI, compose and the registry, but lives in the factory (V4) |
| F8 | **Signing primitives live in the factory but are shared** | DSSE `sign_envelope` and `verify_envelope` and Ed25519 key loading are in `agent_factory.attest`; `agent-pipeline` imports them for ledgers and approvals, and `agent-studio` imports them for key ids. `attest.py` has a second DSSE check, `verify`, next to `verify_envelope` |
| F9 | **Small HTTP JSON clients repeated** | `agent_factory.deploy._get` and the Cloud Run run POST (`deploy.py:171`), `agent_factory.approvals._call`, `agent_studio.agents.Farm._call` and `decide`, `agent_studio.access._fetch` (the JWKS), `agent_testsuite.http_target`. Provider API clients (`openai_compat.py`) are a different kind and stay (V6) |
| F10 | **Two HTML page shells in one package** (V7) | `registry.portal` has its own frame and `STYLE` (`registry.py:144-159`); `skills_portal.shell` is a second one (`skills_portal.py:110-124`) |
| F11 | **The Cloudflare module already names agent-suite things, and its resource addresses are state** (V8) | `cloudflare-tunnel/main.tf`: `…_tunnel_cloudflared.farm`, "A Cloudflare Tunnel into the farm"; renaming a resource address makes Terraform destroy and recreate the tunnel, which issues a new token |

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
    ops --> spec & testsuite & factory
    studio -->|public APIs only| pipeline & factory & ops & testsuite & providers
    factory -. renders a module call .-> infra
    ops -. edge renders a module call .-> infra
```

| Package or folder | Responsibility | May import |
|---|---|---|
| `agent-factory` | From a spec to a released image: build, image, SBOM, attestation, ledger release check, audit package; deployment targets Compose and Cloud Run | `agent-spec`, `agent-testsuite` |
| `agent-ops` (new) | Operating deployed agents: the farm, the registry and portal, the skill catalog, the approvals client, the edge interface with its Cloudflare implementation | `agent-spec`, `agent-testsuite` (skill digests), `agent-factory` |
| `infra/terraform/` (new) | Terraform modules with their own README and CI validation, usable without agent-suite | none (not Python) |
| `agent-studio` | The UI; uses **only** names exported at the top level of the other packages | as today, with the rule of decision 3 |

**The edge interface:**

```python
class Edge(Protocol):
    def validate(self, settings: dict) -> list[str]: ...                      # e.g. Cloudflare: account, zone, team, allow
    def render(self, routes: list[Route]) -> dict[str, str]: ...              # files to write (IaC module call, a Caddyfile, ...)
    def env_example(self, routes: list[Route]) -> list[str]: ...              # what the operator fills in, incl. values known only after apply
    def identity(self, settings: dict, outputs: dict[str, str]) -> "IdentityCheck": ...  # how a service behind it checks the user
```

- **Routes.** `Route` is the contract from decision 4: a hostname label, an internal service URL, and whether the route needs sign-in.
- **Identity.** The studio's Access check (`agent_studio/access.py`) becomes `identity()` of the Cloudflare edge, so another edge comes with its own check.
- **Values known only after apply (V12).** `identity()` takes the edge's **outputs** as well as its settings, because some values exist only after the infrastructure is applied: Cloudflare's audience tag comes from `terraform output`. The documented channel is an environment variable named by `env_example()`.
- **`render()`.** It writes whatever the edge needs, not necessarily IaC.
- **Proof that the interface is generic.** A second, fake edge (a Caddyfile edge in the tests) is part of S5c.

## 3. Steps (one PR each, all green)

| # | Step | Touches | Risk | Check |
|---|---|---|---|---|
| S1 ✅ | **Public APIs.** Export what others use in each package's `__all__`: `agent_pipeline`, `agent_factory`, `agent_testsuite`, later `agent_ops`. Architecture rule, with its scope stated (V2): across packages, only names in `__all__`, plus dunders such as `__version__`; enforced for `src/`, `tests/` and `tools/`. Fix the two current breaches | `__init__.py` files; studio and tools imports; `tests/test_architecture.py` | low | new architecture test fails on a planted deep import; whole suite |
| S2 ✅ | **Contracts in `agent-spec`.** Every format constant and its schema, like `ledger_json_schema` (V5): `farm.json`, the deployment record (`Deployment`, V4), the skill result (one definition), approvals and budget confirmations. Also the token naming helpers and the `Route` model. The studio refuses an unknown `farm.json` format | `agent_spec/farm.py`, `agent_spec/deployment.py` (new); factory, testsuite, pipeline and studio import them | low | schema tests in sync like the other contracts; one definition per format (grep test) |
| S3 ✅ | **`infra/terraform/`.** Move both modules; generic names for the directory, variables and outputs; a README each. **Resource addresses stay the same** (or the README gives the `terraform state mv` lines), so an existing tunnel is not recreated (V8). Rendered projects keep **copying** the module from package data, force-included in the wheel; each release is tagged for outside `git::…?ref=` use (V9) | `infra/`; `farm._terraform`; `targets/cloudrun.py`; `pyproject.toml`; CI | medium | CI runs `fmt -check` and `validate` on `infra/terraform/` itself (V1); the rendered `main.tf` is the same apart from the module path; a test compares the module's resource addresses before and after |
| S4 ✅ | **Signing primitives in one place.** DSSE sign and verify, key loading and key ids in `agent_factory.signing`, exported; remove the duplicate `attest.verify`; `agent_pipeline.signing` stops being a second import path for them; give the Docker call an exported injection point and delete the `agent_factory.attest` seam from `tests/test_architecture.py` (review of S1) | `attest.py`; `agent_pipeline/signing.py`; pipeline, studio and tools imports | low | existing signing, attestation and ledger tests |
| S5a ✅ | **`agent-ops` exists.** New package with `pyproject`, requirements and architecture rows. Move `registry`, `skills_portal` and `approvals`, re-exported from `agent_factory` for now | new package; their tests' imports | low | their tests with only import changes; architecture test |
| S5b ✅ | **Split `farm.py` in place.** `config`, `compose`, `edge`, `systemd`, `check`, still inside `agent_factory` | `farm.py` → `farm/` | medium | `test_farm.py` unchanged; a rendered farm byte-identical to one from before |
| S5c ✅ | **Move the farm to `agent-ops`.** Cloudflare behind `Edge`, with the fake second edge in the tests (V12); a route with `sign_in: false` is refused at the edge layer, with a test (review of S2); the studio imports top-level names only; `use_docker` gets a context manager that restores the previous runner in `finally` (review of S4) | `agent-ops`; studio; CI farm job | **high** | rendered farm byte-identical; CI farm job; the fake edge renders and passes the generic-route tests |
| S5d ✅ | **The `agent-ops` CLI.** Its own entry point, so `agent_factory/cli.py` does not grow (V3). `agent-factory farm/registry/skills/approvals` stay as aliases for **two minor releases** and print a deprecation line on stderr, exit codes unchanged. The docs, C4 and use cases move with it, using the checklist below (V10) | CLIs; systemd unit the farm renders; docs | medium | CLI tests for both names; CI uses the new names, plus one alias check |
| S6 ✅ | **Generic extra services in the farm.** The studio is declared as a service, and the studio-specific code leaves `agent-ops` | `agent-ops` compose and edge; studio README; farm example | medium | studio farm test rewritten as a generic-service test, plus one for the studio as configured |
| S7 ✅ | **Small cleanups.** One HTTP JSON helper per package for internal APIs, including the JWKS fetch (F9); one HTML page shell (F10); models and schemas for approvals, registry entries, the audit package manifest and skill results (left from S2); drop the `run=` parameter of `attest._docker` and `sbom(…, run=…)` in favour of `use_docker` (review of S4); a README and docs pass | several | low | whole suite |

**S2 as done.**

- **Format constants.** All of them are in `agent_spec/formats.py`, and a test refuses a second definition.
- **Schemas.** The deployment record and `farm.json` have schemas and `read_farm`/`load_deployment` readers.
- **Studio.** It refuses another `farm.json` format.
- **Routes.** The farm builds its routes as `Route`s.
- **Left for S7.** Approvals, registry entries, the audit package manifest and skill results keep their constants here, but their schemas need models of their own.

**S3 as done.**

- **The modules.** They are in `infra/terraform/cloudflare-access-tunnel` and `infra/terraform/cloud-run-service`, each with a README (inputs, outputs, state, upgrade). Their variables, outputs and values name no agent-suite concept; the agent-suite values (`AGENT_MODEL`, the labels, the bundle-digest annotation, the DNS comment) are passed by the rendered root.
- **The state.** Every resource address is unchanged. `tests/test_infra.py` pins them, and the module README gives the `terraform state mv` lines for anyone renaming one.
- **The evidence.** The CI Cloud Run deployment and the example farm were rendered with main and with the branch, and planned with dummy credentials. The planned resources, addresses and values are identical. The rendered `main.tf` differs only in the module path; the farm root also passes `dns_comment` explicitly, and the Cloud Run root passes `env`, `labels`, `annotations` and the service account names in place of `model` and `bundle_digest`.
- **Package data.** `agent_factory/terraform` is a link to `infra/terraform`, so an editable install and the wheel carry the same files without a second copy. Hatchling follows the link, which does the job a `force-include` was planned for. CI builds the wheel and checks that every module file is in it. A build needs `infra/` beside `packages/`, so the studio image now keeps the repository layout under `/src`; its first CI run found this.
- **CI.** It runs `terraform fmt -check` and `validate` on each module itself (V1), as well as on the rendered roots.
- **Not done here.** Release tags for `git::…?ref=` use need a release process, which is #59's (installer and upgrade).
- **Review of S4.** `agent_pipeline` modules and tests now import `verified_ledger`, `LedgerSignatureError` and the ledger file names from `agent_factory` (nit 3). Nits 1 and 2 are in S5c and S7 above.

**S5a as done.**

- **The package.** `packages/agent-ops` holds `registry`, `skills_portal` and `approvals`, moved with `git mv`, together with their tests. The only changes are imports: `FactoryError`, `smoke` and `LOCAL_TARGETS` come from `agent_factory`'s public API, which now exports the last two.
- **Its public API.** `registry_add`, `registry_entries`, `registry_remove`, `registry_portal`, `load_skill_catalog`, `skills_page`, `list_approval_requests`, `get_approval_request`, `decide_approval` and `describe_approval`.
- **Direction.** `agent-ops` may import `agent-spec`, `agent-testsuite` (for the skill digests, which the plan's diagram left out) and `agent-factory`. Until S5d the factory's farm and CLI call `agent-ops` too. Since that is a cycle between the two packages, the factory imports `agent-ops` **inside functions only**, and `tests/test_architecture.py` checks it (`TEMPORARY`). The studio now takes `registry_entries` from `agent_ops`. `agent_factory.registry_entries` stays, lazily, until S5d.
- **Installing.** `requirements-dev.txt` and the studio image install `agent-ops`. `agentsuite-factory` does not declare `agentsuite-ops`, because that would be a circular dependency. Its registry, skills, approvals and farm commands need it installed until S5d moves them.

**S5b as done.**

- **The split.** `agent_factory/farm.py` is now a package, and the code was moved without editing it:

  | Module | Holds |
  |---|---|
  | `farm/config.py` | `load` and the farm file's checks |
  | `farm/compose.py` | the Compose project |
  | `farm/edge.py` | the Cloudflare Terraform root |
  | `farm/systemd.py` | the systemd timer |
  | `farm/check.py` | `check` and the portal refresh |
  | `farm/render.py` | `render`, which writes the directory |

  `render` got a module of its own because both `render` and `check` write the portal, and putting it in `__init__` would hide it. `agent_factory.farm` still exports `load`, `compose`, `render`, `check` and `FORMAT`. `test_farm.py` is unchanged apart from one new test.
- **The evidence.** The example farm was rendered with main and with this branch into the same path. The two are byte-identical apart from the timestamps and the interpreter name in the systemd unit, which only reflects how each was run.
- **Review of S5a.**
  - A factory-only install now gets "`agent-factory <command>` needs agentsuite-ops: pip install …" instead of a bare `ModuleNotFoundError`.
  - The temporary direction may be used only in the modules `TEMPORARY` lists: `__init__.py`, for the lazy `registry_entries`; `cli.py`; `farm/check.py` and `farm/render.py`.

**S5c as done.**

- **The move.** The farm package moved with `git mv` to `agent_ops/farm/`, and `test_farm.py` moved with it. The CLI calls `render_farm` and `check_farm` from `agent_ops`. `agent_factory.farm` is gone instead of staying a second home (review of S5b). `TEMPORARY` is down to `__init__.py` and `cli.py`.
- **What the factory exports for it.** `agent-ops` uses only the factory's public names. Newly exported: `describe_deployment`, `FARM_TARGET`, `COMPOSE_HEALTHCHECK`, `COMPOSE_LOCKED`, `hcl` and `terraform_module(name, package=…)`.
- **The edge.** `farm/edge.py` holds the `Edge` protocol, `IdentityCheck`, `CloudflareEdge` and the generic layer: `farm_routes`, `check_routes` and `render_edge`.
  - `render_edge` refuses a route with `sign_in: false`, and a label used twice, before any edge renders (review of S2).
  - The Cloudflare edge owns its farm file checks, its Terraform root, the cloudflared service and its `.env.example` lines.
  - Its `identity()` needs the audience tag, which exists only after apply (V12).
- **Proof that the interface is generic.** `tests/test_edge.py` runs the same tests against Cloudflare and a fake Caddy forward-auth edge (V12). A studio test checks that its own Access verifier agrees with the Cloudflare edge's `IdentityCheck`.
- **Where it differs from §2.**
  - `render`, `env_example` and the new `compose_services` take the farm, because an edge needs its domain, name and settings.
  - `identity()` reads the audience from `outputs["audience"]`.
  - The studio's own lines (`STUDIO_ACCESS_AUD`, the `studio_aud` output) stay where they were. S6 makes the studio a generic service and wires it to `identity()`.
- **Module ownership.** The package that renders a module ships it: `agent_ops/terraform/cloudflare-access-tunnel` and `agent_factory/terraform/cloud-run-service` are links into `infra/terraform`. `tests/test_infra.py` and the CI wheel check follow the owner.
- **Review of S4.** `docker_runner(fake)` is a context manager that restores the previous runner in `finally`. The fixtures and `tools/pipeline_e2e.py` use it.
- **The evidence.** I rendered two farms with main and with this branch into the same path: the example farm, and a rich one with the studio, Ollama with a GPU, a tool server, a skill catalog and two allowed users. Both are byte-identical apart from the timestamps and the interpreter name in the systemd unit, which only reflects how each was run.

**S5d as done.**

- **The command.** `agent-ops farm | registry | skills | approvals` comes from `agent_ops/cli.py`, which holds the factory's parser and handler code, moved unchanged. It is exported as `ops_main`.
- **The old names.** `agent-factory farm | registry | skills | approvals` print "`agent-factory X` is now `agent-ops X`; the old name works until agentsuite 0.3" on stderr, then run the same command. The output and the exit code are the same, and `--help` lists them as moved. Tests and a CI step check this. `TEMPORARY` holds only the factory's `cli.py`, for these aliases. `agent_factory.registry_entries` is gone.
- **What the farm renders.**
  - The systemd unit runs `-m agent_ops.cli farm check`.
  - The headers of `compose.yaml` and `cloudflare/main.tf` say agent-ops.
  - The DNS comment stays "agent-factory farm <name>", because a new one would update every DNS record. That is not worth a refactoring.
  - **For an existing farm:** re-render, then `systemctl --user daemon-reload` (or the system unit).
- **CI, docs and messages.** CI, the docs (not the ADRs, the ideas or this plan, which are records), the examples, the READMEs and the messages in the runtime and the studio use the new names (V10).

**S6 as done.**

- **Generic services.** A farm file can declare web services under `services:`, each with:
  - `name`, `image` and `hostname`, plus `port`;
  - literal `env`, and `pass_env` by name;
  - `volumes` inside the farm directory only;
  - `agent_tokens` and `approver_tokens`;
  - `identity`: the variable names under which the service receives its Access check from the edge;
  - `gitignore`, `mem_limit` and `cpus`.

  Each one gets a route behind sign-in, an Access application and no port. The edge gains `identity_env` and `identity_env_example`.
- **No studio code in rendering.** The compose, edge and render code has no studio branches left.
- **The studio as configured.** `studio:` remains a shorthand. It expands to the entry `agent-studio farm-service` prints, so the studio owns its definition, and a studio test keeps the farm's copy equal to it.
- **What the rich farm renders.** Compared with before, the rich farm's `compose.yaml` and `main.tf` routes are the same, but four things differ:
  - `farm.json` lists the studio under `services` instead of `studio`;
  - the `studio_aud` output's description reads "The studio service's Access audience tag …";
  - the two `.env.example` comments name it a service;
  - the compose header names agent-ops (S5d).

  The Terraform output name `studio_aud` and every resource are unchanged.
- **Tests.** The studio farm test is now a shorthand test. There is a generic-service test, seven refusals of a wrong service, and an identity test that runs against both edges.

**S7 as done.**

- **One HTTP JSON client per package (F9).** The studio's `agent_studio/http.py` serves the agents' API (`_call` and `decide`) and the Access key fetch. The factory's `_get` also does the smoke task's POST. The approvals client in agent-ops and `call_agent` in the test suite were already single.
- **One page shell (F10).** It is in `agent_ops/page.py`. The agent view uses it with or without the skill catalog's menu, so a farm without skills has the same look as one with them.
- **Records.** `ApprovalRecord`, `BudgetRecord`, `RegistryEntry`, `AuditPackageManifest` and `SkillResult` are in `agent_spec.records`. Each has a committed schema (`agent-suite schema --kind …`), and each writer's tests check that what it writes is valid.
- **`run=` is gone** from `attest._docker` and `sbom`; `use_docker` / `docker_runner` is the one way to replace docker (review of S4).
- **The docs pass.** The farm, registry, skills and held-call sections moved from the factory README to the agent-ops README. Links followed them, and the agent-spec README lists the records.

**The refactoring is done.** S1 to S7 are complete. What stays temporary:
- the old `agent-factory` command names, until 0.3, with `TEMPORARY` in the architecture test;
- the farm's `studio:` shorthand, which a test keeps equal to `agent-studio farm-service`.

**Order.** S1, S2 and S4 first: they make the move safe. S3 can run in parallel with them. Then S5a to S5d in order, and S6 last.

**Out of scope, stated so nobody expects it (V3).** The two largest modules stay as they are in this refactoring:

- `agent_testsuite/cli.py` (615 lines). It also hosts the spec, policy, catalog and risk file commands, because `agent-spec` has no CLI.
- `agent_studio/app.py` (625 lines).

They are candidates for a later issue.

**Checklist of what is tied to current paths (V10).** S5a to S5d go through it:

- **Tests.** In `packages/agent-factory/tests/`: `test_farm.py`, `test_registry.py`, `test_skills_portal.py`, `test_attest.py` and `test_package.py`. Also `tests/test_pipeline_e2e.py` and `tests/test_architecture.py` (`PACKAGES`, `ALLOWED`).
- **Tools.** `tools/pipeline_e2e.py`.
- **CI.** `.github/workflows/ci.yml`: the farm, registry and approvals commands, and the terraform job.
- **Requirements.** `requirements-dev.txt`.
- **Docs.** `README.md`, `docs/README.md`, `docs/architecture.md`, `docs/c4.md`, `docs/user-guide.md`, `docs/use-cases.md`, `docs/server-setup.md`, `docs/roadmap.md`, `docs/design/portal/README.md`.
- **Skills.** `skills/`.

## 4. Open questions

1. **The package name.** `agent-ops` (operating agents, including approvals) or `agent-farm` (narrower)? The plan uses `agent-ops`.
2. **The edge as its own package.** Is it its own package (`agent-edge`) from the start, since Cloudflare will be used outside agent-suite? Or a module of `agent-ops` until a second user appears?
3. **How a rendered project gets a Terraform module.** Copy it from installed package data, as today, or reference a versioned source (`git::…?ref=vX`)? Copying works offline and pins exactly; a source reference keeps one copy.
4. **The aliases.** Keep the old commands for one minor version or two? Should they print a deprecation line on stderr?
5. **The signing module.** Is it `agent_factory.signing`, or its own small package, since the pipeline, the factory and the studio all use it and `agent-spec` must stay free of cryptography (ADR 0015)?
6. **Anything the reviewers find** that should change the order or the scope (section 5).

**Recommended answers.** The plan takes Vibe's answers below; the maintainer decides:

1. `agent-ops`.
2. The edge stays a module of `agent-ops` until a second edge exists.
3. Rendered projects copy package data, and releases are tagged for outside use.
4. The aliases stay for two minor releases, with a deprecation line.
5. The signing primitives go to `agent_factory.signing`.

**Vibe's answers** (review on #57, branch `ccr-1759e2ce-kwtod4`; baseline 647 tests + `tools/pipeline_e2e.py` green before reviewing):

1. **The package name: `agent-ops`.** What moves is the farm, the registry and portal, the skill catalog and the approvals client — operating deployed agents, not only the farm. `agent-farm` would undersell the contents and age badly if the registry and portal stay.
2. **The edge: not its own package yet.** What must be usable outside agent-suite is the Terraform module and its variable contract, which S3 puts in `infra/terraform/` (no Python needed). The Python edge is consumed only by `agent-ops` until a second user appears: keep it as `agent_ops.edge` with the Cloudflare implementation, and promote to `agent-edge` when a second implementation lands.
3. **Rendered projects get the module by copying installed package data — the status quo.** `farm.py:370-373` already copies the module into the rendered project and pins `source = "./modules/cloudflare-tunnel"` (`farm.py:350`); copying works offline, pins exactly, and keeps the rendered `main.tf` byte-identical. Canonical files in `infra/terraform/`, force-included in the `agent-ops` wheel; publish a git tag per release so outside users may instead use `git::…?ref=vX` (needs network at `terraform init`).
4. **The aliases: two minor releases, with a deprecation line on stderr, exit code unchanged.** The old commands are used in CI (`.github/workflows/ci.yml:72-99`), in the systemd timer the farm renders, and in docs and skills; one release is too abrupt at 0.x.
5. **The signing module: `agent_factory.signing`, exported at top level.** The allowed directions already let `agent-pipeline` and `agent-studio` import the factory, and `agent-spec` stays crypto-free (ADR 0015), so a separate package adds a dependency edge for no boundary gain. Note `agent_pipeline/signing.py:19-25` is already a facade over `attest` and `ledger` — after S4 there should be one exported place, not two import paths.

## 5. Reviewers' findings

*For the reviewers (Vibe, the maintainer) to add their own findings here: what the plan misses, what it gets wrong, and what they would do differently. Each finding should have its evidence, as in section 1. A finding accepted here changes the steps above in the same PR.*

**Status (29 Nov 2026).** All twelve findings were checked against the code and are **accepted**. §1 to §3 now carry them, as noted by V-numbers in the text:

- V1 corrects F4;
- V2 corrects §1 and scopes the S1 rule;
- V3 is stated as out of scope;
- V4 and V5 widen S2;
- V6 widens F9 and S7;
- V7 becomes F10;
- V8 becomes F11 and goes into S3, as does V9;
- V10 is the checklist under §3;
- V11 splits S5 into S5a to S5d;
- V12 changes the edge interface and adds a fake second edge.

One nuance on Vibe's F7 note: `agent_runtime/server.py` reads `AGENT_TOKEN` and `AGENT_APPROVER_TOKEN` inside the container. That is the container's own name, not the farm's per-agent `.env` name, so it stays. The per-agent names are the ones that move to `agent-spec`.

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
