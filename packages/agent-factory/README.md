# agent-factory

Builds a tested agent bundle from an Agent Spec, packages it as a container image and deploys it. The factory is split into three stages. Overall picture and target platforms: [factory/README.md](../../factory/README.md).

| Stage | Command | Output | Status |
|---|---|---|---|
| 1. Building the agent | `agent-factory catalog`, `agent-factory build` | Tool catalog and agent bundle (a directory) | Implemented |
| 2. Containerisation | `agent-factory image` | Container build context and image | Implemented |
| 3. Deployment | `agent-factory deploy`, `agent-factory smoke` | A running, verified agent | Implemented: Docker Compose and Google Cloud Run (Terraform) |
| Release evidence | `agent-factory sbom`, `keygen`, `attest`, `verify-attestation` | Bill of materials and a signed attestation | Implemented |
| Audit package | `agent-factory package`, `verify-package` | One directory with the bundle, risk assessment, SBOM, attestation and run ledger | Implemented (ADR 0017, proposed) |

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

## Farm, registry, portal and skill catalog

These are operations commands. They moved to [agent-ops](../agent-ops/README.md) (ADR 0020): `agent-ops farm`, `agent-ops registry` and `agent-ops skills`. The old `agent-factory` names work until agentsuite 0.3.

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

`agent-ops approvals list / show / approve / deny`: see [agent-ops](../agent-ops/README.md#approving-held-tool-calls-adr-0018).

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
