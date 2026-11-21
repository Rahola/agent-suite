# Plan: a local agent farm behind Cloudflare

Status: the farm, the Cloudflare module and the scheduled check are implemented ([ADR 0014](../adr/0014-agent-farm-behind-cloudflare.md), `agent-factory farm`). Your own installation and the use cases are the next steps. Recorded 15 Nov 2026.

The goal is to get a lightweight version running on your own server, publish the portal and the agents in a controlled way through Cloudflare Tunnel and Access, and gather ideas from use about what the platform is worth using for. The cloud targets (Cloud Run, Kubernetes, Azure) wait until the purpose is clearer.

## Overview

```mermaid
flowchart LR
    user[User in a browser<br/>or an API client] --> access[Cloudflare Access<br/>sign-in]
    access --> edge[Cloudflare network]
    edge -. tunnel outbound from the server .- cf
    subgraph server[Your server, no open inbound ports]
        cf[cloudflared] --> portal[Portal<br/>static page]
        cf --> a1[Agent 1]
        cf --> a2[Agent 2]
        a1 --> llm[(Ollama or<br/>a model API)]
        a2 --> llm
        timer[Scheduled check] --> reg[(Registry)]
        reg --> portal
    end
```

- No inbound port is opened on the server. `cloudflared` connects to Cloudflare outbound from the server.
- Sign-in happens in Cloudflare Access before a request reaches the server. The agents' own tokens stay in use as well.
- Ollama is not published through the tunnel. The agents use it on the internal network.

## Decision: which repository the Cloudflare Terraform belongs in

It is split in two depending on whether it is a **reusable part** or **your own installation**. The same model is already used for Cloud Run ([ADR 0013](../adr/0013-cloud-target-registry-and-signing.md)).

| What | Where | Why |
|---|---|---|
| Terraform module: the tunnel, DNS records and Access applications for the farm's agents and portal | **agent-suite** (shipped with the factory, like the Cloud Run module) | The module is generic: anyone can deploy a farm with their own domain. The factory renders it into the deployment directory, and CI checks it with `fmt` and `validate`. |
| Your own installation: the domain, account and zone ids, the e-mail addresses allowed to sign in, the Terraform state | **A separate private directory** (e.g. `~/runtimes/agent-suite`, its own git repository, outside `~/Github`) | These are the details of one environment and do not belong in a public tool. The state (`terraform.tfstate`) contains the tunnel secret, so it belongs in neither repository. |

The separate repository is small: the rendered root (`main.tf`), a variables file without secrets and a README. The module is updated by rendering again with a newer version of agent-suite.

**Terraform state:** at first a local state on the server, backed up. If the installation is managed from several machines, the state moves to remote storage (e.g. Cloudflare R2 as an S3-compatible backend). The state is never committed.

## Cloudflare: what is needed

No paid subscription is needed. The only mandatory cost is a domain.

| What | Price | Note |
|---|---|---|
| Cloudflare account, Free plan | €0 | DNS and the tunnel |
| Cloudflare Tunnel (`cloudflared`) | €0 | |
| Zero Trust Free (Access) | €0 for fewer than 50 users | Sign-up usually asks for a payment method even though the price is €0. Logs are kept for about a day. |
| Domain | about €10–20 a year | See below |

Prices and terms change, so check them when you sign up.

**Domain.** Cloudflare's own Registrar has not supported the .fi top-level domain. Options:

- .com, .dev or similar directly from Cloudflare: at cost, and the domain is in Cloudflare right away.
- A domain from another registrar (e.g. .fi from a Finnish registrar), after which the nameservers are changed to Cloudflare.

Do not use the free `trycloudflare.com` quick tunnels: Access sign-in cannot be put in front of them, so the service would be open to the internet.

### Step by step

1. **Account.** Create an account in the Cloudflare dashboard and turn on two-factor authentication right away (My Profile → Authentication).
2. **Domain.** Register with Cloudflare (Domain Registration → Register Domains) or add one bought elsewhere (Add a domain → Free) and change the nameservers at the registrar to the two Cloudflare gives you. Wait until the status is *Active*.
3. **Zero Trust.** Open Zero Trust, choose a team name (the sign-in address becomes `<team>.cloudflareaccess.com`) and the Free plan.
4. **Sign-in method.** Zero Trust → Settings → Authentication. The e-mail one-time PIN is ready to use and is enough to begin with. GitHub sign-in can be added later.
5. **API token for Terraform.** My Profile → API Tokens → Create Custom Token, permissions:
   - Account → Cloudflare Tunnel → Edit
   - Account → Access: Apps and Policies → Edit
   - Zone → DNS → Edit, limited to your domain

   Store the token in your password manager and, on the server, in the environment variable `CLOUDFLARE_API_TOKEN`. Not in a file in a repository.
6. **Ids.** Note the Account ID and the Zone ID (on the domain's Overview page). They are not secrets, and they go in the installation repository's variables file.

The tunnel, the DNS records and the Access applications are **not** created by hand in the dashboard. Terraform creates them, so the configuration is code and reproducible.

### Server

- Docker and the Docker Compose plugin.
- No inbound ports opened in the firewall.
- If the agents use local models: Ollama installed. The GPU and the amount of memory decide which models are usable; otherwise a model API is used (e.g. Mistral).

## What agent-suite needs

| Missing now | Solution |
|---|---|
| The Compose target deploys one agent | `agent-factory farm`: one Compose project, several agents on a shared internal network, no ports on the server's external network |
| No TLS and no sign-in | `cloudflared` as a farm service; the Cloudflare module creates the tunnel, the DNS and the Access rules |
| The portal is a file | A lightweight static server (e.g. Caddy) as a farm service |
| The registry's `verified` is momentary | A scheduled check (systemd timer): the registry is checked e.g. every hour and the portal refreshed |
| The Ollama adapter not run against a real service | Run `agent-suite compare` with local models on the server and record the results |

Implemented: the agents, the portal and the check have been run with real Docker. The Cloudflare module has been checked with `terraform validate`; `apply` is run in your own installation. Usage: [the agent-factory package README](../../packages/agent-factory/README.md#agent-farm).

## Use cases

### Testing the quality of skills (e.g. a public skill collection)

The test suite tests skills **as input**: the path of the skill under test is given at run time, and agent-suite neither depends on nor links to the repository under test.

- **Triggering:** does the skill trigger on the prompts it should, and stay silent on others. Measures how precise the description field is.
- **Tasks:** acceptance tasks are done with the skill's instructions on several models (`compare`). The result shows on which models the skill works and where it breaks.
- **Security:** injection and spoof tests with the skill's inputs, e.g. an instruction hidden in a document being processed.
- **Output:** a quality report with fix suggestions.

### Agent farm

2–3 agents on your own server, found through the portal behind the Cloudflare Tunnel, signed in with Access.

### Work (architecture)

- **ADR reviewer:** reads an architecture decision and compares it with the principles and earlier decisions.
- **Governance → policy demo with public material:** e.g. the EU AI Act and public-sector AI guidance → Policy → an agent that is approved or rejected based on the policy. The whole chain without customer data.
- **Requirement → agent workshop:** the design skill turns a description into a spec, the factory builds it and the test suite gives the findings. Works as a live demo.
- **Model comparison in Finnish:** the same task set on local and API models; quality, cost and latency.

### Free time

- **Notes assistant on a local model:** questions about your own notes, data never leaves the machine.
- **Home lab agent:** read access to the server's state (disks, containers, backups), a weekly report. Writing actions only with approval, so the approval path gets tested in real use.
- **News digest from chosen sources:** the input is foreign content, so the injection tests are genuinely relevant.

### Portfolio

- **A public, read-only portal view:** agent cards, test results and signatures are visible; the agents stay behind Access.
- **The chain end to end with one example:** governance document → policy → spec → build → tests → signed release → portal. A short video and a write-up of it.
- **A skill quality report and a model comparison** published as results.
- **A series of posts based on the ADRs.**

## Order

1. ~~**agent-suite:** the farm, the Cloudflare module and the scheduled registry check.~~ Done.
2. **Your own installation:** Cloudflare account, domain and token (above), server, installation repository, first agents and Ollama comparisons.
3. **agent-suite:** testing skills (triggering, tasks on several models, injections, report), run first on an external skill collection.
4. **Portfolio:** the chain end to end with one example, once 1–3 work.

## Open questions

- Local models or an API: depends on the server's GPU and memory.
- Is the portal shown publicly without sign-in, or is everything behind Access? A public view must not reveal the agents' addresses or internal tools beyond what is intended.
- Sign-in method: the e-mail code is enough for one user; if the farm is shown to others, GitHub sign-in and group-based rules.
