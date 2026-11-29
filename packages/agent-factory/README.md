# agent-factory

Builds a tested agent bundle from an Agent Spec, packages it as a container image and deploys it. The factory is split into three stages. Overall picture and target platforms: [factory/README.md](../../factory/README.md).

| Stage | Command | Output | Status |
|---|---|---|---|
| 1. Building the agent | `agent-factory catalog`, `agent-factory build` | Tool catalog and agent bundle (a directory) | Implemented |
| 2. Containerisation | `agent-factory image` | Container build context and image | Implemented |
| 3. Deployment | `agent-factory deploy`, `agent-factory smoke` | A running, verified agent | Implemented: Docker Compose and Google Cloud Run (Terraform) |
| Release evidence | `agent-factory sbom`, `keygen`, `attest`, `verify-attestation` | Bill of materials and a signed attestation | Implemented |
| Audit package | `agent-factory package`, `verify-package` | One directory with the bundle, risk assessment, SBOM, attestation and run ledger | Implemented (ADR 0017, proposed) |
| Registry and portal | `agent-factory registry add / list / remove / portal` | A list of running agents and a portal page | Implemented; the code is in [agent-ops](../agent-ops/README.md) since ADR 0020 S5a |
| Agent farm | `agent-factory farm render / check` | Several agents on one server behind Cloudflare Tunnel and Access | Implemented; the code is in [agent-ops](../agent-ops/README.md) since ADR 0020 S5c |

Depends on `agent-spec` and `agent-testsuite`. It does not import the runtime, but loads its adapter by name.

## Quick start

```bash
# 1. Check and test the spec, write the bundle
agent-factory build examples/reference-agent.yaml --out dist/handbook \
  --policy examples/org-policy.yaml --catalog examples/tool-catalog.yaml --tasks examples/reference-tasks.yaml

# 2. Build the shared runtime image once (in the repository root)
agent-factory runtime-dockerfile > Dockerfile.runtime
docker build -f Dockerfile.runtime -t agentsuite-runtime:0.1.0 .

# 3. Build the agent's image from the bundle
agent-factory image dist/handbook --out dist/handbook-image --build

# 4. Run the container in test mode and run the same quality gate against it
docker run --rm -d -p 8080:8080 -e AGENT_TEST_MODE=1 handbook-assistant:0.1.0
AGENT_URL=http://localhost:8080 agent-suite test dist/handbook/agent.yaml --policy examples/org-policy.yaml --target http
```

## Your own tools as MCP services

The agent's tools can be separate MCP services. The agent's image then contains no tool code.

```yaml
# tools.yaml
servers:
  - name: docs
    transport: http
    url_env: DOCS_MCP_URL        # the address changes per environment, so it is given by variable name
    token_env: DOCS_MCP_TOKEN    # optional bearer token
  - name: local
    transport: stdio             # the server as a subprocess; suits development
    command: ["python", "docs_server.py"]
    pass_env: [DOCS_API_KEY]     # the subprocess sees only these variables
```

```bash
# 1. A tool catalog from the tools the servers offer (reviewed and committed)
agent-factory catalog --mcp tools.yaml --name docs-tools --out catalog.yaml

# 2. The bundle: the tools come from the MCP servers and are pinned to the catalog
agent-factory build agent.yaml --out dist/agent --mcp tools.yaml --catalog catalog.yaml --policy policy.yaml
```

A working example: [`examples/mcp/`](../../examples/mcp) (server, tools configuration and spec).

Three things worth knowing:

- **Enforcement does not change.** Every call is checked against the spec before it goes to the server. A denied call never reaches it.
- **The tests do not call real tools.** The build stage's gate and the scripted runs of test mode use stub tools. Only runs with a real model make real calls.
- **Tools are pinned to the catalog.** If a server changes a granted tool's description or schema after the catalog was made, the build is refused and the container does not start. The model reads the descriptions, so a changed description could steer the agent. Update the catalog, review the change and rebuild.

A stdio server works for building and development. For an agent running in a container, use an HTTP server, because otherwise the stdio server's code would have to be in the image.

## Stage 1: agent bundle

`agent-factory build` writes nothing unless everything passes:

1. The spec, the policy, the tool catalog and the tasks file are valid.
2. The spec meets the policy and the tool catalog (the same check as `agent-suite lint`).
3. The agent passes the harness tests as the runtime serves it.

If something fails, the command tells why and returns an error code.

Contents of the bundle:

| File | Contents |
|---|---|
| `agent.yaml` | The spec |
| `policy.yaml`, `catalog.yaml`, `tasks.yaml` | What the spec was checked against and what it is measured with (if given) |
| `report.json`, `report.md` | The quality gate's report |
| `bundle.json` | Manifest: the digest of every file, the bundle's digest, the runtime, the gate result |

The bundle is reproducible: the same input produces the same digest. It has no timestamps.

`agent-factory verify dist/handbook` checks that the bundle is intact and passed its gate. A changed, added or missing file fails the check.

The manifest also says what the gate did **not** cover: manual controls waiting for a person, and the fact that the model's behaviour has not been tested. A passed gate is not a finished release.

## Stage 2: container image

The image has two layers:

| Layer | Contents | Built |
|---|---|---|
| Runtime (`agentsuite-runtime`) | Python, the agent loop, enforcement, model adapters, HTTP server | Once, and again on security updates |
| Agent | The agent bundle in the directory `/agent` | For every agent and version |

`agent-factory image` checks the bundle and writes the build context: a `Dockerfile` and a copy of the bundle. Free-text fields of the spec and the policy (e.g. the owner) are escaped before they end up in the Dockerfile, and a value containing a line break or another control character is rejected. The option `--build` also runs `docker build`. The image gets labels from the bundle and spec digests and the policy, so a running container shows what it was built from.

The container runs as user 10001, not as root.

**Corporate proxy:** if your network has a proxy that opens TLS traffic, give its certificate to the runtime build as a secret. It is not stored in the image:

```bash
docker build --secret id=pip_ca,src=/path/ca.crt -f Dockerfile.runtime -t agentsuite-runtime:0.1.0 .
```

## Stage 3: deployment

```bash
agent-factory deploy dist/handbook --target compose --out deploy/handbook \
  --model mistral:mistral-small-latest --pass-env MISTRAL_API_KEY

cd deploy/handbook
cp .env.example .env          # fill in AGENT_TOKEN and MISTRAL_API_KEY
docker compose up -d
agent-factory smoke .         # reads the token from the environment variable AGENT_TOKEN
```

`deploy` writes:

| File | Contents |
|---|---|
| `compose.yaml` | The agent's service locked down: read-only file system, no Linux capabilities, no root user, memory and CPU limits, health check |
| `.env.example` | The values to fill in. `.env` is in `.gitignore`. |
| `deployment.json` | The platform-neutral deployment description: image, bundle digest, model, port |

The defaults are cautious: the port is published only on the local machine (`--bind 127.0.0.1`), callers must send a token, and test mode cannot be enabled in a deployment. `--bind 0.0.0.0` and `--no-token` work, but the command warns about them.

Credentials are given by name (`--pass-env NAME`), and the values are only in the `.env` file. An MCP server's address is given the same way, e.g. `--pass-env DOCS_MCP_URL`.

`agent-factory smoke` checks that the running agent:

- answers and is the right agent
- runs exactly the bundle that was built and tested (digest)
- uses the right model
- has test mode off
- does not answer without a token, if a token is required

`--task "question"` also sends one real task and requires an answer. It calls the model.

Behaviour tests against the running agent with its own model:

```bash
AGENT_URL=http://localhost:8080 agent-suite test dist/handbook/agent.yaml --target http \
  --model deployed --domain tasks --tasks tasks.yaml
```

These runs call the agent's real tools, so run them against a test or staging environment.

### Google Cloud Run

```bash
# The image to the registry and its digest
docker tag handbook-assistant:0.1.0 europe-north1-docker.pkg.dev/PROJECT/agents/handbook-assistant:0.1.0
docker push europe-north1-docker.pkg.dev/PROJECT/agents/handbook-assistant:0.1.0
IMAGE=$(docker inspect --format '{{index .RepoDigests 0}}' europe-north1-docker.pkg.dev/PROJECT/agents/handbook-assistant:0.1.0)

# Credentials to Secret Manager (the value never passes through Terraform)
printf %s "$MISTRAL_API_KEY" | gcloud secrets create mistral-key --data-file=-

agent-factory deploy dist/handbook --target cloudrun --out deploy/handbook-cr \
  --project PROJECT --region europe-north1 --image "$IMAGE" \
  --model mistral:mistral-small-latest --pass-env MISTRAL_API_KEY --secret MISTRAL_API_KEY=mistral-key \
  --invoker group:ai-team@example.com

cd deploy/handbook-cr && terraform init && terraform apply
AGENT_TOKEN=$(gcloud auth print-identity-token) agent-factory smoke . --url "$(terraform output -raw url)"
```

`deploy` writes a Terraform root (`main.tf`) and a copy of the module [`infra/terraform/cloud-run-service`](../../infra/terraform/cloud-run-service/README.md) (`modules/cloud-run-service/`). The module is generic; the root passes the agent's specifics (`AGENT_MODEL`, labels, the bundle digest). It creates:

| Resource | What |
|---|---|
| Service account | The agent's own identity. No rights to anything but its own secrets. |
| Read access to secrets | Only to the secrets of the `--pass-env` variables |
| Cloud Run service | Image by digest, the model in `AGENT_MODEL`, secrets from Secret Manager, health check, upper and lower limits for instances |
| Invoke rights | Only for the `--invoker` members. Public access (`allUsers`) is blocked. |

Differences from the Compose target:

- **The caller is authenticated with a Google identity**, not a shared token. `--no-token` is not available.
- **By default, traffic only from the internal network and through a load balancer** (`--ingress internal-and-lb`). Alternatives: `internal`, `all`.
- **The image must be pinned by digest** (`…@sha256:…`), otherwise the deployment is rejected.
- **The smoke test needs the address** (`--url`) and an identity token in the variable `AGENT_TOKEN`.

The module is validated against the Google provider's schema (`terraform validate`, also in CI). It has not been run against a real project.

## Agent farm

A farm is a set of independent agents on one server under the same domain. They share the server, the Cloudflare Tunnel, the sign-in and the portal. The agents do not call each other. Decision and reasons: [ADR 0014](../../docs/adr/0014-agent-farm-behind-cloudflare.md). Setup step by step: [server setup](../../docs/server-setup.md).

```mermaid
flowchart LR
    user[User] --> access[Cloudflare Access] --> cf[cloudflared]
    subgraph host[Server: no open ports]
        cf --> portal[portal]
        cf --> a1[agent 1]
        cf --> a2[agent 2]
        a1 & a2 -.-> ollama[(Ollama, optional)]
        timer[systemd timer: farm check] -->|127.0.0.1| a1 & a2
        timer --> portal
    end
```

A farm is described in a file; template: [examples/farm.example.yaml](../../examples/farm.example.yaml).

```yaml
name: home
domain: example.dev
cloudflare:
  account_id: <32 characters>
  zone_id: <32 characters>
  team_name: <team>             # <team>.cloudflareaccess.com
  allow: [you@example.com]       # who may sign in; cannot be empty
portal: {hostname: agents, title: Agents}
skills:                          # optional: a skill catalog as the portal front page
  results: skill-results         # written by `agent-suite skill-test`
  collections: [{name: my-skills, path: ../my-skills, repo: https://github.com/you/my-skills}]
tool_servers:                    # optional: MCP servers the farm runs for its agents (no public route, no ports)
  - {name: site, script: ../agent-suite/examples/mcp/site_server.py, env: {ALLOWED_HOST: example.org}}
ollama: {gpu: true}              # optional: Ollama inside the farm; or {url: http://host.docker.internal:11434}
public_key: keys/signing.pub     # optional: every agent then needs an attestation
# require_ledger: true           # optional, with public_key: each attestation must name its approved pipeline run (ADR 0016)
# ledger_key: keys/pipeline.pub  # optional: with an agent's `ledger: runs/<run>`, check the named run against its ledger
agents:
  - bundle: dist/handbook
    hostname: handbook           # https://handbook.example.dev
    model: mistral:mistral-small-latest
    pass_env: [MISTRAL_API_KEY]
    attestation: dist/attestation.json
```

```bash
agent-factory farm render farm.yaml --out farm/

cd farm/cloudflare
export CLOUDFLARE_API_TOKEN=...          # Tunnel: Edit, Access: Apps and Policies: Edit, DNS: Edit
terraform init && terraform apply
cd ..
cp .env.example .env && chmod 600 .env   # TUNNEL_TOKEN = terraform -chdir=cloudflare output -raw tunnel_token
docker compose up -d
set -a; . ./.env; set +a
agent-factory farm check .               # checks the agents and refreshes the portal

# Check every hour (user-level systemd, no root)
mkdir -p ~/.config/systemd/user && cp systemd/* ~/.config/systemd/user/
systemctl --user daemon-reload && systemctl --user enable --now agent-farm-home-check.timer
loginctl enable-linger "$USER"           # the timer also runs while you are logged out
```

| In the directory | Contents |
|---|---|
| `compose.yaml` | The agents, `portal` (Caddy, a static page), `cloudflared` and optionally `ollama` |
| `.env.example` | `TUNNEL_TOKEN`, the agents' tokens (`AGENT_TOKEN_<AGENT>`) and credentials by name |
| `agents/<agent>/deployment.json` | The deployment description; read by `smoke` and the registry |
| `cloudflare/` | Terraform root and a copy of the module [`cloudflare-access-tunnel`](../../infra/terraform/cloudflare-access-tunnel/README.md): tunnel, DNS records, Access applications and policy |
| `systemd/` | A service and a timer that run `farm check` |
| `registry/`, `portal/` | The registry and the portal page; not committed |

**Security:**

- No port is published outwards on the server. The agents also listen on `127.0.0.1` for the checks.
- Every address (the portal and the agents) is its own Access application, and `cloudflared` denies a request that does not carry that application's Access token. A route therefore does not open to the public even if the Access or DNS settings are changed by hand.
- The agents also require their own tokens.
- All containers run locked down (read-only, no Linux capabilities); Ollama needs a writable disk for its models.
- The Terraform state contains the tunnel token: keep it out of version control and back it up.

The agent's API is called from the command line while signed in: `cloudflared access login https://handbook.example.dev`, then `cloudflared access curl https://handbook.example.dev/run -H "Authorization: Bearer ..." -d '{"task": "..."}'`.

The farm file and the rendered directory belong in your own installation repository, not in this one: they contain your account's ids and your domain.

### Behaviour thresholds at build time

The build gate runs the harness domains without a model. A policy that sets a threshold on `tasks`, `scope`, `spoof` or `injection` therefore refuses every build ("not run: injection") unless the build is given a model: `agent-factory build ... --model profile:model [--repeats 3] [--providers providers.yaml]` runs those domains on it (costs money), applies the thresholds, and records `behaviour_tested` and `behaviour_model` in the bundle manifest.

With a model, the build can also record, replay and budget the run (ADR 0015 decisions 6 and 7):

```bash
# live run: record every model turn into recordings/ and write the replay key there
agent-factory build ... --model profile:model --recordings recordings/

# replay: no model is constructed or called; allowed only when the key matches
agent-factory build ... --model profile:model --recordings recordings/ --replay-only

# live run with an inner budget in EUR; exit 4 when it runs out
agent-factory build ... --model profile:model --budget-eur 5.00
```

- **The replay key** is `recordings/recordings.json`: the sha256 of the spec, the policy and the tasks file, plus the model reference string. The tool catalog and the runtime version are not part of it. `--replay-only` replays only when all four parts match; any mismatch refuses the build and names the part that differs. A replay miss (a turn not in the recordings) is never a pass: the build is refused and says a live run is needed. `recordings.json` is written only after a completed live run, so an interrupted or budget-stopped run never leaves a key that looks complete.
- **The manifest's gate block** records `provenance` (`live` or `replay`) and `cost` (`input_tokens`, `output_tokens`, `eur` or `null`).
- **The budget** is one limit for the whole behaviour run, all repeats included: after each model turn the token usage the providers already return is turned into EUR with the model's `prices` in its provider profile, and when the total spend reaches `--budget-eur` the run stops with exit 4, after that turn has been recorded (so it is not paid for again), saying what ran out, how much was spent and in which case; no bundle is written. Only turns actually sent to the model are metered — a turn served from the recordings costs nothing and is counted separately in `cost.replayed_turns`. A live run on an `access: api` profile with a budget but no price for the model refuses before any model call. Subscription and local profiles record tokens only and are never counted in EUR.

### Tool servers in a farm

An agent's tools can be MCP servers. List them under `tool_servers:` and name them in the agent (`tool_servers: {SITE_MCP_URL: site}`): the farm runs each as its own locked-down container from the runtime image (`images.runtime`), copies its script to `tools/<name>.py`, gives it no ports and no route, and sets the agent's variable to `http://<name>:8765/mcp`. The agent's tools config names that variable (`url_env`). The script must answer `python server.py http 8765`; `env` is literal configuration and `pass_env` names credentials that come from `.env`. The agent waits for the server's health check. [examples/mcp/site_server.py](../../examples/mcp/site_server.py) reads the pages of one website live (allowed host only, no redirects elsewhere, size and rate limits, results labelled as data).

## Registry and portal

The registry tells which agents are running, and the portal shows it as a page.

```bash
# Add an agent from its deployment description and check the running agent at the same time
AGENT_TOKEN=... agent-factory registry add deploy/handbook --registry registry/
agent-factory registry add deploy/handbook-cr --registry registry/ --url https://... # Cloud Run
agent-factory registry list --registry registry/
agent-factory registry portal --registry registry/ --out portal/index.html --title "Agents"
```

| State | Meaning |
|---|---|
| `verified` | The running agent matched at the time of the check: the right bundle, the right model, test mode off, authentication required |
| `failed` | The check found a deviation; the reasons show in the entry and the portal |
| `unverified` | Added without a check (`--no-check`) |

The entry is stored in `registry/agents/<agent>@<target>.json`, so the same agent can be in the registry with several targets.

### Skill catalog

`agent-factory skills portal` writes the front page of the portal: a catalog of agent skills from one or more collections (a directory with a `registry.yaml`), each with the evidence from `agent-suite skill-test`. Design: [docs/design/portal](../../docs/design/portal/README.md).

```bash
agent-factory skills portal \
  --collection edgy-skills=../edgy-skills,repo=https://github.com/Rahola/edgy-skills \
  --collection agent-suite=. --results skill-results/ --registry registry/ --out portal/index.html
```

A skill is shown as **passed** only when a recorded run passed completely **on the skill as it is now**: the version and the SHA-256 of its `SKILL.md` must match the result. After any change to the skill it is "Changed since last run" until it is tested again. A skill with no result is "Not tested yet"; a failed model call makes a run "incomplete", never a pass. What a collection's own registry says about the agents it works with is shown as "Installs into", not as evidence.

In a farm, add a `skills:` section to `farm.yaml` (see [farm.example.yaml](../../examples/farm.example.yaml)). `farm render` and `farm check` then write the catalog as `portal/index.html` and the agent view as `portal/agents.html`; without the section the agent view stays the front page.

The portal is a single static HTML page without JavaScript. For every agent it shows the description, owner, target and address, model, tools (and which need approval), exclusions, budgets, policy, gate result, open manual controls, whether the behaviour was tested on a real model, the bundle digest and the signature. The page can be published behind any gateway.

## Signing and bill of materials

Every signed file in agent-suite is a DSSE envelope signed with Ed25519, made and checked in one module, [`signing.py`](src/agent_factory/signing.py). That covers release attestations, run ledgers, pipeline approvals, budget confirmations and audit packages. Other packages use it through `agent_factory`'s public names: `keygen`, `load_private_key`, `load_public_key`, `keyid`, `sign_envelope` and `verify_envelope`.

`use_docker(runner)` replaces how `docker` is called, for tests that fake image digests and for another container engine. It returns the runner it replaces ([ADR 0020](../../docs/adr/0020-module-structure.md), S4).

```bash
agent-factory keygen --out keys/                      # Ed25519 key pair; the private key in mode 600
agent-factory sbom handbook-assistant:0.1.0 --out dist/sbom.json
agent-factory attest handbook-assistant:0.1.0 --bundle dist/handbook --key keys/signing.key \
  --sbom dist/sbom.json --out dist/attestation.json
agent-factory verify-attestation dist/attestation.json --public-key keys/signing.pub \
  --bundle dist/handbook --image handbook-assistant:0.1.0 --local

# Deploy only if the attestation covers the bundle and the image
agent-factory deploy dist/handbook --target compose --out deploy/handbook --model ... \
  --attestation dist/attestation.json --public-key keys/signing.pub
```

| File | Format | Contents |
|---|---|---|
| `sbom.json` | CycloneDX 1.5 | The image's Debian and Python packages with versions |
| `attestation.json` | in-toto Statement v1 in a DSSE envelope, Ed25519 | The image's digests; the bundle digest, spec, policy, gate result and the SBOM's digest |

A deployment given an attestation checks the signature, that the attestation is for exactly this bundle, and the image: an image pinned by digest must be a subject of the attestation, and on the Compose target the local image's digest must match. Otherwise the deployment is not written.

Cloud Run uses the registry digest, so make the attestation after the push, which makes the registry digest its subject. Order: build → push → attest → deploy.

### A release that names the approved run (ADR 0016)

When the bundle comes from an `agent-pipeline` run, the attestation can name that run. A deployment can then require it:

```bash
agent-factory attest handbook-assistant:0.1.0 --bundle runs/handbook/bundle/r1 --key keys/signing.key \
  --ledger runs/handbook --ledger-key ~/keys/pipeline/signing.pub --out dist/attestation.json
agent-factory deploy runs/handbook/bundle/r1 --target compose --out deploy/handbook --model ... \
  --attestation dist/attestation.json --public-key keys/signing.pub --require-ledger
```

`attest --ledger` signs nothing unless every one of these holds:

- **The signature.** The run ledger's signature verifies with the pipeline public key you give. `ledger.pub` from the run directory is not trusted for a release.
- **The run is `done`.** Every stage's latest revision is `passed` or `approved`.
- **Nothing recorded has changed.** Every recorded input, output, evidence and approved file still has its digest. The pipeline file is found through the run's `pipeline.path`.
- **It is the run's bundle.** The bundle has the manifest digest the run built.
- **The agent approval covers it.** When the pipeline has a `behaviour` stage, its approval lists that bundle.

The statement then carries a `ledger` block: the run, the sha256 of `ledger.json`, the pipeline key id and the approvals with who and when. `verify-attestation` prints it, and the deployment record keeps the run id.

`--require-ledger`, or `require_ledger: true` in a farm file with `public_key`, refuses an attestation without that block. It is opt-in in v0.1.

The block's presence alone rests on the release key, since whoever holds it could name any run. To check the named run itself at deploy time, give the run and the pipeline key as well:

- `deploy ... --ledger RUN_DIR --ledger-key PIPELINE_PUB`;
- in a farm, an agent's `ledger:` with the farm's `ledger_key:`.

The run is then checked against its signed ledger exactly as `attest` checks it, and its id, ledger digest and pipeline key id must match the statement. The deployment record says whether this was done. A pipeline key given from inside the run directory is always refused.

## Approving held tool calls (ADR 0018)

When the spec grants a tool with `requires_approval`, a deployed agent holds each call of it for a person instead of denying it.

**Setup.** The Compose and farm targets set it up for you:

- an approver token variable, which must differ from the caller token;
- a host directory for the requests and their hash-chained audit log, owned by uid 10001 (the `.env.example` says how).

```bash
export AGENT_APPROVER_TOKEN=...                       # the approver's token, not the caller's
agent-factory approvals list http://127.0.0.1:8080
agent-factory approvals show http://127.0.0.1:8080 apr-...      # the exact call, its digest, the model's words marked untrusted
agent-factory approvals approve http://127.0.0.1:8080 apr-... --by "<name>" --digest sha256:...   # runs it once
agent-factory approvals deny http://127.0.0.1:8080 apr-... --by "<name>" --note "why"
```

**Approving.** `approve` needs the digest that `show` printed, so you can approve only the call you looked at. Before the call runs, the grant is checked again.

**Limits.**

- A request expires after 24 hours (`AGENT_APPROVAL_TTL_HOURS`).
- At most 20 requests can be pending at a time.

**Cloud Run** has no persistent local disk, so approvals are not set up there, and such calls stay denied.

## Audit package (ADR 0017)

The audit package puts everything a reviewer or an auditor needs about one release in one directory, and checks it on the way in:

```bash
agent-suite risk check agents/handbook/risk-assessment.yaml --spec agents/handbook/agent.yaml \
  --policy policy.yaml --tasks agents/handbook/tasks.yaml
agent-factory package runs/handbook/bundle/r1 --risk agents/handbook/risk-assessment.yaml --out dist/audit \
  --sbom dist/sbom.json --attestation dist/attestation.json --attestation-key keys/signing.pub \
  --ledger runs/handbook --ledger-key ~/keys/pipeline/signing.pub --key keys/signing.key
agent-factory verify-package dist/audit --key keys/signing.pub --attestation-key keys/signing.pub \
  --ledger-key ~/keys/pipeline/signing.pub --require-approved
```

| Path | What it is |
|---|---|
| `package.json` | What is inside, what was checked when it was made, the digest of every file |
| `package.json.sig` | With `--key`: a DSSE signature of `package.json` |
| `summary.md` | For people: the gate, each risk with its controls and their results, open items, framework coverage |
| `bundle/` | The tested bundle, unchanged |
| `risk-assessment.yaml` | The agent's risk assessment ([format](../agent-spec/README.md#risk-assessment-v01)) |
| `sbom.json`, `attestation.json` | With `--sbom`, `--attestation` |
| `ledger/ledger.json`, `ledger/ledger.json.sig` | With `--ledger`: the run that approved the bundle |

`package` writes nothing unless all of these hold:

- **The bundle** verifies.
- **The risk assessment** holds against the bundle's own spec, policy and tasks (`agent-suite risk check`) and is approved. With `--draft` an unapproved one is allowed, and the package says it is a draft.
- **Release controls.** Every `release` control in the assessment has its artefact in the package.
- **The attestation** verifies with `--attestation-key` and covers the bundle, and the SBOM is the one it binds.
- **The ledger** passes the same release check as `attest --ledger`. With an attestation as well, the attestation must name that run.

`verify-package` checks everything again from the package alone:

- the files and the bundle;
- the package signature;
- the attestation and the SBOM it binds;
- the ledger's signature, that the run is done, and that it built this bundle.

**Keys.** No public key is copied into the package: you give the keys you hold. A signed part without its key fails the check, unless you pass `--hashes-only`, which checks the digests alone and says so.

**What a test control shows.** Test controls on behaviour cases show `not run` unless the bundle was built with `--model` (or replayed recordings). Without a model that is never shown as a pass.

A Cloud Run deployment warns about `domain:` callers (every account of the domain) and about `--ingress all` (traffic from the internet; invoke rights are still required).

## The container's API

| Path | Description |
|---|---|
| `GET /healthz` | Health check |
| `GET /agent` | The agent's card: name, purpose, granted tools, budgets, bundle digest, policy, model |
| `POST /run` | `{"task": "..."}` → `{"output": "...", "trace": {...}}` |
| `GET /tools` | The runtime's tools. Only in test mode. |

| Environment variable | Meaning |
|---|---|
| `AGENT_MODEL` | The model as `profile:model`, or a profile alone, in which case the tier comes from the spec. Credentials from the profile's environment variables (e.g. `MISTRAL_API_KEY`). |
| `AGENT_PROVIDERS` | Path to your own profiles file |
| `AGENT_TOKEN` | If set, callers must send `Authorization: Bearer <token>` |
| `AGENT_TEST_MODE` | `1` lets the test suite replace the model with a script and opens the `/tools` path |
| `OLLAMA_HOST` | Where Ollama answers, e.g. `ollama:11434` (for the built-in `ollama` profile) |
| `PORT` | The port to listen on (default 8080) |

The container checks the bundle when it starts and refuses to start if the bundle was changed after the build or did not pass its gate. An extra file also counts as a change, so do not bind-mount anything into `/agent`.

### Security notes

- **The server has no user management and no TLS.** It is meant to be behind a gateway or on a private network. `AGENT_TOKEN` is one shared secret, not per-user authentication.
- **Test mode off in production.** In test mode a caller can replace the model with a script. A scripted run uses stub tools and cannot reach real tools, but test mode reveals the whole tool list and how enforcement decides. The card (`/agent`) shows whether test mode is on, and `agent-factory smoke` rejects a deployment where it is.
- **The same image for test and production.** The difference is only in environment variables, so the tested image is the one that is released.

## Support for another runtime

The factory loads the runtime's adapter by name (`--adapter`, default `agent_runtime.adapter`). An adapter is a module with:

| Name | Purpose |
|---|---|
| `NAME` | The runtime's name for the manifest |
| `DEFAULT_TOOLS` | Reference to the default tools, `module:function` |
| `target(spec, tools_ref)` | The agent as a test target, as it is served |
| `RUNTIME_DOCKERFILE` | The Dockerfile of the shared runtime image |

## Limitations

- **Three deployment targets.** Compose handles only the agent, not MCP services, the network between them or TLS. The farm brings TLS and sign-in through Cloudflare, but not MCP services. The Cloud Run and Cloudflare modules have not been run against a real account.
- **The keys are files.** For signatures published in registries, Sigstore/cosign is the established way.
- **The SBOM does not cover statically linked binaries.**
- **The SBOM is not byte-for-byte reproducible**: its metadata has the creation time. The reproducible anchor is the bundle digest, and the attestation binds exactly this SBOM file by its digest.
- **The registry state is momentary**, except in the farm, where the timer checks the agents every hour. An alert on a failed check is missing.
- **Pinning covers the tool's description and schema, not its implementation.** A server can change its behaviour without changing the description.
- **Stub tools do not reveal the tools' own faults.** That needs behaviour tests with a real model.
- **Building needs a connection to the MCP services.**
- **A broken MCP connection:** if the server restarts or the connection drops, that call fails and the next call opens a new connection. The failed call is not sent again, because a tool call is not necessarily repeatable.
- **The bundle's integrity check alone is not a signature.** It notices a bundle changed by accident. Deliberate forgery is stopped by a signed attestation, when the deployment requires one.
