---
name: local-server-install
version: "1.0.0"
description: >
  Install agent-suite on a local Linux server with its installer: the agent farm behind Cloudflare
  Tunnel and Access, the portal, the studio, a first agent and the hourly check. Use this whenever
  someone asks to set up, install, deploy, bring up, upgrade or remove agent-suite, the farm or the
  studio on a server, or to get "everything working" on their own machine. The procedure says what
  you may do yourself, where you must stop and ask, how to verify each step and how to roll back.
category: operations
tags: [install, server, farm, cloudflare, operations]
agents: []
requires_tools: [agent-ops, agent-factory]
---

# Install agent-suite on a local server

You are installing agent-suite on the server you run on, for the person in front of it. The installer (`install/install.sh` in the checkout) does the work; you run it, read what it says, fix what it names, and run it again. Each of its nine steps checks what is already done, so running it again is always safe.

The person keeps three things to themselves, and you never take them over: **Cloudflare changes**, **secrets**, and **anything that costs money**.

## Rules

1. **Never read or print a secret.** That covers `farm/.env`, anything under `keys/`, `CLOUDFLARE_API_TOKEN` and API keys. Do not `cat`, `grep` or `source` them in your own commands, and do not ask for them in the conversation. The installer asks for secrets without echo, and the person types them.
2. **Never confirm Cloudflare yourself.** Do not pipe `apply` or `yes` into the installer, and do not run `terraform apply` or `terraform destroy` yourself. The person reads the plan and types the word.
3. **Do not run commands that call a model** (`--model`, `agent-suite compare`, `agent-providers check`) unless the person asks: they cost money. The installer calls none.
4. **Never loosen a setting to get past an error.** That covers Access, the allowed e-mails, a policy, a threshold, a `sign_in`, and `--yes` on Cloudflare. Find the cause instead.
5. **Ask before every change outside the installation directory:** installing a system package, `sudo`, adding the user to the docker group, `loginctl enable-linger`, and anything in the checkout.
6. Keep command approval on. Membership in the docker group is effectively root.

## Procedure

### 1. Read the situation (you may do this yourself)

- `git -C <checkout> log -1 --oneline`, then `install/install.sh --help`.
- Check whether an installation exists: `ls ~/runtimes/agent-suite` (or the `--dir` the person named). If `farm.yaml` is there, this is an **upgrade**: go to step 6.
- Run `install/install.sh --dry-run`. It changes nothing. Read the preflight lines:
  - each `warn` is something missing, with the command that installs it;
  - propose those commands to the person, and run them only after they agree.

### 2. Collect the answers (ask the person)

The installer needs non-secret answers. Ask for them in one message, unless the person already gave them:
- the domain;
- the Cloudflare Account ID and Zone ID;
- the Zero Trust team name;
- the e-mail addresses that may sign in;
- the first agent's model (`mistral:…`, `anthropic:…`, `openai:…` or `ollama:…`), and for Ollama, `inside`, `gpu` or its URL on the host;
- whether to run the studio;
- the names of the existing DNS records.

The portal, agent and studio hostnames (default `agents`, `handbook`, `studio`) must not be any of those existing names.

Write the answers to a file **outside the checkout**, for example `~/runtimes/agent-suite.answers`, in the format of `install/answers.example`. They are not secret.

### 3. Run the installer up to Cloudflare (you may do this)

Ask the person to `export CLOUDFLARE_API_TOKEN=...` in the terminal the installer runs in. Do not ask them to tell you the token. Then run:

```bash
install/install.sh --answers ~/runtimes/agent-suite.answers --skip-cloudflare
```

Verify each step from the installer's output. Every step prints `ok` lines; an `error:` line names the cause.

| Step | Verified by |
|---|---|
| 2 | `ok agent-ops, agent-factory, agent-studio installed` |
| 3 | three `wrote … signing.key (keep it secret, mode 600)` lines, or `key exists` |
| 4 | `ok answers in …; farm.yaml studio.yaml` (or `unchanged`) |
| 5 | `gate: passed`, and each image built without an error |

If a step fails, fix the cause and run the same command again. Do not edit files under `farm/`: they are rendered, and the next run overwrites them.

### 4. Cloudflare and the secrets (the person decides)

Tell the person to run the installer **themselves**, in their terminal, without `--skip-cloudflare`:

```bash
install/install.sh --answers ~/runtimes/agent-suite.answers
```

They will:
- read the plan, which the installer has already checked contains only additions;
- type `apply`;
- type the model's API key when step 7 asks.

You wait for them. If the installer refuses the plan ("would change or delete existing Cloudflare resources"), a hostname clashes with an existing record. Change that `*_HOSTNAME` in the answers file, delete `~/runtimes/agent-suite/farm.yaml` (it is rewritten from the answers), and have them run it again.

### 5. Verify (you may do this)

Step 8 of the installer verifies everything. Read its output:

- `verified   handbook-assistant` from `agent-ops farm check`;
- `ok the studio answers`, if the studio is on;
- `ok every hostname asks for sign-in first`: each public URL answered with a redirect to `<team>.cloudflareaccess.com`;
- `ok the hourly check runs`. If there is no systemd user session, tell the person how to run the check themselves.

Then ask the person to open the portal URL from the summary in a browser. Cloudflare must ask them to sign in before anything is shown, and the portal must show the agent as `verified`.

Finally, tell them what to back up, from the summary: `keys/`, `farm/.env` and `farm/cloudflare/terraform.tfstate`.

### 6. Upgrade (you may run it; Cloudflare is theirs)

```bash
git -C <checkout> pull          # ask first: it changes the checkout
install/upgrade.sh
```

The upgrade:
- reinstalls the packages and rebuilds the images;
- re-renders the farm, keeping `.env` and the Terraform state;
- checks again.

If the new render changes Cloudflare, it shows the plan and the person types `apply`. Give it `--yes` only if the person agreed to restart the containers.

## Roll back

| Situation | Do |
|---|---|
| The installer stopped with `error:` | Fix what it names and run the same command again |
| The plan wanted changes or deletions | Nothing was applied. Change the hostname in the answers, delete `farm.yaml`, and run again |
| A hostname answered without sign-in | The installer stopped. Run `cd ~/runtimes/agent-suite/farm && docker compose down`, and tell the person to check the Access applications |
| An agent is not verified | `docker compose logs <agent>` in `farm/`. A missing API key is in `.env`: ask the person to run the installer again, which asks for empty values |
| Undo the installation | `install/uninstall.sh` stops the containers and the timer. With `--cloudflare`, the person types `destroy`; with `--purge`, they type the directory's path |

## Done when

- The portal answers through Access, and the agent is `verified`.
- The studio, if it is on, answers through its own Access application.
- The hourly check is scheduled.
- The person knows the URLs and what to back up.
- Nothing secret was shown in the conversation.
