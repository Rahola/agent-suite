# agent-ops

Operating agents once they are deployed: the registry of running agents and its portal page, the skill catalog page, and the approver's client for held tool calls ([ADR 0018](../../docs/adr/0018-held-calls-and-human-approval.md)). It is the package [ADR 0020](../../docs/adr/0020-module-structure.md) splits out of `agent-factory`, which is again about "spec to released image".

| Module | What it does | Command today |
|---|---|---|
| `registry` | Records deployed agents from their deployment records, checks them with the factory's smoke test, and writes the portal page | `agent-ops registry add / list / remove / portal` |
| `skills_portal` | A static catalog page of agent skills with their `agent-suite skill-test` evidence | `agent-ops skills page` |
| `approvals` | Lists, shows, approves and denies held calls over a running agent's `/approvals` API, with the approver token | `agent-ops approvals list / show / approve / deny` |
| `farm` | Several agents on one host: the farm file (`config`), the Compose project, the rendered directory, the systemd timer, and `check` | `agent-ops farm render / check` |
| `farm/edge.py` | The `Edge` interface and the Cloudflare edge: a tunnel with every route behind Access, as a Terraform root calling [infra/terraform/cloudflare-access-tunnel](../../infra/terraform/cloudflare-access-tunnel/README.md) | (part of `farm render`) |

Depends on `agent-spec`, `agent-testsuite` and `agent-factory`. Other packages use only the names in `agent_ops.__all__`, for example `from agent_ops import registry_entries`.

## Status

Moving the operations code out of `agent-factory` takes several steps ([refactoring plan](../../docs/design/refactoring-plan.md), S5a to S5d):

- **S5a.** This package exists, with the registry, the skill catalog and the approvals client.
- **S5b and S5c.** The farm is split into parts and moves here, with Cloudflare behind an edge interface. This package also ships the Cloudflare Terraform module.
- **S5d.** This package has its own `agent-ops` command. The old `agent-factory farm / registry / skills / approvals` names print a deprecation line and work until agentsuite 0.3.

## Upgrade notes

- **Since S5d,** the farm's systemd unit runs `agent_ops.cli farm check`. After re-rendering, copy the units again and run `systemctl --user daemon-reload` (`install/upgrade.sh` does both).
- **Since S6,** `farm.json` lists the studio, like every extra service, under `services`; the old `studio` key is gone. Readers that use `read_farm` keep working (it allows extra fields); a reader that looked for `studio` must look in `services`.

## The edge

An `Edge` publishes the farm's routes. It does four things:

- `validate` checks its own section of the farm file;
- `render` writes its files, for example a Terraform root or a proxy configuration;
- `compose_services` adds the services it runs inside the farm, such as cloudflared;
- `env_example` adds the `.env.example` lines it needs, including values that exist only after apply.

`identity` returns the `IdentityCheck` for a service that verifies the signed-in user itself: the header, the issuer, the key URL and the audience. `render_edge` checks the routes before any edge sees them. It refuses a route without sign-in, and a label used twice.

`tests/test_edge.py` runs the same tests against the Cloudflare edge and a fake Caddy forward-auth edge, which shows that the interface does not assume Cloudflare.

The old `agent-factory` names hand over to `agent-ops` until 0.3. The factory imports this package only inside that one function, because this package imports the factory (`tests/test_architecture.py`).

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
agent-ops farm render farm.yaml --out farm/

cd farm/cloudflare
export CLOUDFLARE_API_TOKEN=...          # Tunnel: Edit, Access: Apps and Policies: Edit, DNS: Edit
terraform init && terraform apply
cd ..
cp .env.example .env && chmod 600 .env   # TUNNEL_TOKEN = terraform -chdir=cloudflare output -raw tunnel_token
docker compose up -d
set -a; . ./.env; set +a
agent-ops farm check .               # checks the agents and refreshes the portal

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

### Tool servers in a farm

An agent's tools can be MCP servers. List them under `tool_servers:` and name them in the agent (`tool_servers: {SITE_MCP_URL: site}`): the farm runs each as its own locked-down container from the runtime image (`images.runtime`), copies its script to `tools/<name>.py`, gives it no ports and no route, and sets the agent's variable to `http://<name>:8765/mcp`. The agent's tools config names that variable (`url_env`). The script must answer `python server.py http 8765`; `env` is literal configuration and `pass_env` names credentials that come from `.env`. The agent waits for the server's health check. [examples/mcp/site_server.py](../../examples/mcp/site_server.py) reads the pages of one website live (allowed host only, no redirects elsewhere, size and rate limits, results labelled as data).

## Registry and portal

The registry tells which agents are running, and the portal shows it as a page.

```bash
# Add an agent from its deployment description and check the running agent at the same time
AGENT_TOKEN=... agent-ops registry add deploy/handbook --registry registry/
agent-ops registry add deploy/handbook-cr --registry registry/ --url https://... # Cloud Run
agent-ops registry list --registry registry/
agent-ops registry portal --registry registry/ --out portal/index.html --title "Agents"
```

| State | Meaning |
|---|---|
| `verified` | The running agent matched at the time of the check: the right bundle, the right model, test mode off, authentication required |
| `failed` | The check found a deviation; the reasons show in the entry and the portal |
| `unverified` | Added without a check (`--no-check`) |

The entry is stored in `registry/agents/<agent>@<target>.json`, so the same agent can be in the registry with several targets.

### Skill catalog

`agent-ops skills portal` writes the front page of the portal: a catalog of agent skills from one or more collections (a directory with a `registry.yaml`), each with the evidence from `agent-suite skill-test`. Design: [docs/design/portal](../../docs/design/portal/README.md).

```bash
agent-ops skills portal \
  --collection edgy-skills=../edgy-skills,repo=https://github.com/Rahola/edgy-skills \
  --collection agent-suite=. --results skill-results/ --registry registry/ --out portal/index.html
```

A skill is shown as **passed** only when a recorded run passed completely **on the skill as it is now**: the version and the SHA-256 of its `SKILL.md` must match the result. After any change to the skill it is "Changed since last run" until it is tested again. A skill with no result is "Not tested yet"; a failed model call makes a run "incomplete", never a pass. What a collection's own registry says about the agents it works with is shown as "Installs into", not as evidence.

In a farm, add a `skills:` section to `farm.yaml` (see [farm.example.yaml](../../examples/farm.example.yaml)). `farm render` and `farm check` then write the catalog as `portal/index.html` and the agent view as `portal/agents.html`; without the section the agent view stays the front page.

The portal is a single static HTML page without JavaScript. For every agent it shows the description, owner, target and address, model, tools (and which need approval), exclusions, budgets, policy, gate result, open manual controls, whether the behaviour was tested on a real model, the bundle digest and the signature. The page can be published behind any gateway.

## Approving held tool calls (ADR 0018)

When the spec grants a tool with `requires_approval`, a deployed agent holds each call of it for a person instead of denying it.

**Setup.** The Compose and farm targets set it up for you:

- an approver token variable, which must differ from the caller token;
- a host directory for the requests and their hash-chained audit log, owned by uid 10001 (the `.env.example` says how).

```bash
export AGENT_APPROVER_TOKEN=...                       # the approver's token, not the caller's
agent-ops approvals list http://127.0.0.1:8080
agent-ops approvals show http://127.0.0.1:8080 apr-...      # the exact call, its digest, the model's words marked untrusted
agent-ops approvals approve http://127.0.0.1:8080 apr-... --by "<name>" --digest sha256:...   # runs it once
agent-ops approvals deny http://127.0.0.1:8080 apr-... --by "<name>" --note "why"
```

**Approving.** `approve` needs the digest that `show` printed, so you can approve only the call you looked at. Before the call runs, the grant is checked again.

**Limits.**

- A request expires after 24 hours (`AGENT_APPROVAL_TTL_HOURS`).
- At most 20 requests can be pending at a time.

**Cloud Run** has no persistent local disk, so approvals are not set up there, and such calls stay denied.
