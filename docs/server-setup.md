# Agent farm on your own server: setup guide

This guide takes you from an empty Cloudflare account and your own server to a working agent farm that is used from the internet behind sign-in. The work has two parts: preparing Cloudflare happens in the browser, and setting up the server is done either by hand with commands or with a coding agent (e.g. Claude Code) on the server.

Background: [ADR 0014](adr/0014-agent-farm-behind-cloudflare.md), [use case UC7](use-cases.md#uc7-an-agent-farm-on-a-home-server), [the farm README](../packages/agent-ops/README.md#agent-farm).

```mermaid
flowchart LR
    subgraph browser[In the browser]
        c1[Cloudflare account] --> c2[Domain to Cloudflare<br/>DNS only] --> c3[Zero Trust Free] --> c4[API token]
    end
    subgraph server[On the server]
        s1[Docker, Python,<br/>Terraform] --> s2[agent-suite +<br/>pytest] --> s3[Agent bundle<br/>and images] --> s4[Installation repo +<br/>farm.yaml] --> s5[terraform plan<br/>and apply] --> s6[.env +<br/>compose up] --> s7[farm check +<br/>timer]
        s1 -.-> inst[install/install.sh<br/>does s2-s7 in one run] -.-> s7
    end
    c4 --> s5
```

## Part 1: Cloudflare (in the browser)

Details and prices: [local agent farm](ideas/local-agent-farm.md#cloudflare-what-is-needed).

### 1.1 Account

Create an account. If you sign in with a Google account, the sign-in is protected by Google's two-step verification; make sure it is on. If you create a password, turn on Cloudflare's own two-factor authentication (My Profile → Authentication).

### 1.2 Domain

**A new domain from Cloudflare:** the fastest route, because nothing is moved.

**An existing domain:** do these in this order.

1. **Add the domain to Cloudflare** and choose the Free plan. Cloudflare imports the current DNS records.
2. **Compare the records.** Compare Cloudflare's list with the current provider's DNS view line by line. The NS records are not imported. Cloudflare's scan finds the usual names (www, mail, cpanel…), but can miss rare subdomains and SRV records: add the missing ones by hand.
3. **Set every imported record to DNS only** (grey cloud). Everything then works as before. Records related to e-mail (the MX target, `mail`, `ftp`, `cpanel`) must never be proxied.
4. **Check DNSSEC** at the registrar or with [ICANN Lookup](https://lookup.icann.org). If it is on, turn it off before changing the nameservers and turn it on again later through Cloudflare.
5. **Check the domain's renewal.** Automatic renewal or paying the invoice, and the contact e-mail, are in order. An expired domain breaks everything regardless of where the DNS is.
6. **Change the nameservers** in the registrar's *customer pages* (not in the web hosting control panel; editing the NS rows in the DNS zone does not change the nameservers). Write down the old ones so you can roll back.
7. **When the status is Active, test:** the website, the subdomains and e-mail in both directions.

Note:

- **After the change, DNS changes are made in Cloudflare.** Changes in the web hosting DNS editor no longer have any effect.
- **Registration and billing stay with the registrar** unless the domain is transferred separately.

### 1.3 Zero Trust

1. Go to `one.dash.cloudflare.com`, or choose Zero Trust from the account's home page (not from the domain's menu).
2. Choose a team name (sign-in address `<team>.cloudflareaccess.com`) and the Free plan.
3. Check that the sign-in method is **One-time PIN** (Integrations → Identity providers).
4. **Do not use the "Get started" wizards.** Terraform creates the tunnel, the DNS records and the Access applications.

### 1.4 API token for Terraform

My Profile → API Tokens → Create Token → **Start from scratch (Custom)**:

| Scope | Permission | Level |
|---|---|---|
| Account | Cloudflare Tunnel | Edit |
| Account | Access: Apps and Policies | Edit |
| Zone | DNS | Edit |

- **Zone resources:** only the farm's domain. **Account resources:** your own account.
- **Expiry:** 90 days. The token is only needed when running Terraform.
- **IP filtering:** leave empty, unless Terraform always runs from the same fixed address.
- **Storage:** in a password manager. Cloudflare shows the token only once.

### 1.5 Collect for the farm file

| Item | Where | Secret? |
|---|---|---|
| Account ID | The dashboard's address bar or the domain's Overview | No |
| Zone ID | The domain's Overview, right-hand side | No |
| Team name | Zero Trust → Settings | No |
| Allowed e-mail addresses | Who may sign in | No, but personal data: keep the installation repository private |
| API token | Password manager | **Yes** |

## Part 2: Server

### 2.1 Requirements

- Linux (the commands in this guide are for Debian and Ubuntu), Docker and the Docker Compose plugin, Python 3.11+, git and Terraform.
- **Firewall:** no inbound ports are opened. The tunnel connects outbound from the server.
- **Local models (Ollama):** a GPU and enough memory. Otherwise the agents use a model API.

**The installer does 2.2 and 2.3 for you:** `install/install.sh`, with a coding agent if you like. See [Install on a local server](install-with-an-agent.md). The steps below are the same, by hand.

### 2.2 Setup by hand

```bash
# Docker
curl -fsSL https://get.docker.com | sh
sudo usermod -aG docker $USER            # log out and back in

# Python, git and Terraform
sudo apt install -y python3-venv git gnupg
wget -O- https://apt.releases.hashicorp.com/gpg | sudo gpg --dearmor -o /usr/share/keyrings/hashicorp.gpg
echo "deb [signed-by=/usr/share/keyrings/hashicorp.gpg] https://apt.releases.hashicorp.com $(lsb_release -cs) main" \
  | sudo tee /etc/apt/sources.list.d/hashicorp.list
sudo apt update && sudo apt install -y terraform

# agent-suite
git clone https://github.com/Rahola/agent-suite.git ~/agent-suite
cd ~/agent-suite
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/pytest -q

# The first agent (the reference agent) and the images
A=.venv/bin/agent-factory
R=~/runtimes/agent-suite   # the runtime lives outside ~/Github, see 2.3
mkdir -p $R/bundles
$A build examples/reference-agent.yaml --out $R/bundles/handbook \
  --policy examples/org-policy.yaml --catalog examples/tool-catalog.yaml --tasks examples/reference-tasks.yaml
$A runtime-dockerfile > Dockerfile.runtime
docker build -f Dockerfile.runtime -t agentsuite-runtime:0.1.0 .
$A image $R/bundles/handbook --out $R/bundles/handbook-image --build
```

If the repository is private, clone it to the server with your own SSH key or a read-only deploy key, not a personal token.

### 2.3 The farm

The farm file and the rendered directory belong in **their own private installation directory**, not in this repository. `~/Github` holds only version-controlled development repositories; the running environment lives in `~/runtimes/<name>` (here `~/runtimes/agent-suite`), together with the built bundles.

```bash
mkdir -p ~/runtimes/agent-suite/bundles && cd ~/runtimes/agent-suite && git init
cp ~/agent-suite/examples/farm.example.yaml farm.yaml
# Fill in: domain, cloudflare.account_id, zone_id, team_name, allow, agents (bundle paths ~/runtimes/agent-suite/bundles/...)

~/agent-suite/.venv/bin/agent-ops farm render farm.yaml --out farm/
cd farm/cloudflare
export CLOUDFLARE_API_TOKEN=...          # type it yourself; do not store it in a file
terraform init
terraform plan                           # read the plan before applying, see below
terraform apply
cd ..
cp .env.example .env && chmod 600 .env   # fill in yourself; TUNNEL_TOKEN: terraform -chdir=cloudflare output -raw tunnel_token
docker compose up -d
set -a; . ./.env; set +a
~/agent-suite/.venv/bin/agent-ops farm check .
```

**What `terraform plan` may show:** only additions (`+ create`):

- one tunnel and its configuration
- one Access policy
- one Access application for each of the farm's addresses
- one CNAME record for each of the farm's addresses

If the plan contains changes (`~`) or deletions (`-`) of existing records, **do not run apply**. Then a farm address most likely has the same name as an existing record: change the agent's or the portal's `hostname` in the farm file and render again.

**Scheduled check:**

```bash
mkdir -p ~/.config/systemd/user && cp systemd/* ~/.config/systemd/user/
systemctl --user daemon-reload && systemctl --user enable --now agent-farm-<name>-check.timer
loginctl enable-linger "$USER"
```

**Check in a browser:** open `https://agents.<domain>`. Cloudflare must ask you to sign in before anything is shown, and the portal must show the agents as `verified`.

### 2.4 Setup with a coding agent (e.g. Claude Code)

The shortest way with an agent is the installer and the [local-server-install skill](../skills/operations/local-server-install/SKILL.md): see [Install on a local server](install-with-an-agent.md#with-a-coding-agent). The message below is for doing the steps without the installer.

A coding agent running on the server can do sections 2.2–2.3: it runs the commands, reads the errors and fixes them. The repository's instructions (`AGENTS.md`) and skills are available to it.

```bash
curl -fsSL https://claude.ai/install.sh | bash      # or: npm install -g @anthropic-ai/claude-code
cd ~/agent-suite && claude
```

**Safety:**

- **Keep command approval on.** Do not use a mode that bypasses permissions: membership in the Docker group is effectively root access.
- **Set secrets yourself in the terminal.** `CLOUDFLARE_API_TOKEN` and the values in `.env` do not belong in the conversation. The agent should not read the `.env` file.
- **Commands that call a model cost money.** They are not run without being asked.

**Starting message for the agent** (fill in the parts in brackets):

```text
First read AGENTS.md, docs/server-setup.md, docs/use-cases.md (UC6 and UC7)
and packages/agent-factory/README.md (section Agent farm).

Goal: an agent farm on this server behind Cloudflare Tunnel and Access.
Situation:
- The domain [domain] is active in Cloudflare. The existing DNS records are DNS only;
  do not change or delete them. Their names: [list, e.g. www, mail, ftp, cpanel, ...].
- Zero Trust (Free) is set up, sign-in method One-time PIN.
- There is an API token for Terraform (Tunnel Edit, Access Apps and Policies Edit, DNS Edit for this domain).
  I set it myself in CLOUDFLARE_API_TOKEN; do not ask for it in the conversation.
- agent-suite is cloned in ~/agent-suite.

Do part 2 of docs/server-setup.md step by step and ask before every change to the system:
1. venv, pip install -r requirements-dev.txt and pytest.
2. Check Docker, Docker Compose and Terraform; propose installing whatever is missing.
3. Build the reference agent's bundle, the runtime image and the agent image.
4. Create the runtime directory ~/runtimes/agent-suite (a private git repository, outside ~/Github) with farm.yaml from examples/farm.example.yaml.
   Ask me for the Account ID, Zone ID, team name, allowed e-mail addresses and model (API or Ollama).
   The farm's addresses must not have the same names as the existing records.
5. farm render and terraform plan. Show me the plan before apply; it may contain only additions.
6. Tell me what goes in the .env file; I fill in the values myself. Do not read the .env file.
7. docker compose up -d, farm check and the systemd timer at user level.

Rules: do not run commands that call a model (--model, compare, agent-providers check) without asking.
Do not loosen the policy, constraints or Access settings to fix an error.
```

## Rollback

| Situation | Do this |
|---|---|
| Something stopped working after moving the domain | Add the missing record to Cloudflare. In an emergency, restore the old nameservers in the registrar's customer pages. |
| The farm is to be removed | `docker compose down` in the farm directory and `terraform destroy` in `cloudflare/`. They remove only the tunnel, records and Access applications the farm created. |
| The API token leaked | Delete the token in Cloudflare (My Profile → API Tokens) and make a new one. |
| The tunnel token leaked | `terraform apply -replace=module.tunnel.cloudflare_zero_trust_tunnel_cloudflared.farm`, update `TUNNEL_TOKEN` and restart `cloudflared`. |

Maintenance and checklists: [guidelines](guidelines.md#checklist-before-deployment).
