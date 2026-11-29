# Install on a local server, by hand or with a coding agent

One path from a clean Linux server to a working installation:
- the farm behind Cloudflare Tunnel and Access;
- the portal;
- the studio;
- a first agent;
- the hourly check.

The installer does every step. A coding agent on the server can run it for you, following the [local-server-install skill](../skills/operations/local-server-install/SKILL.md). Either way you take the decisions that matter: Cloudflare changes, secrets, and anything that costs money.

This guide builds on [server-setup.md](server-setup.md) and does not replace it. Its part 1 (Cloudflare in the browser) comes first, and its part 2 shows the same steps by hand.

## Before you start (about 30 minutes, in the browser)

Do [server-setup.md, part 1](server-setup.md#part-1-cloudflare-in-the-browser):

1. The domain is active in Cloudflare, with the existing records as DNS only.
2. Zero Trust (Free) is set up, with One-time PIN sign-in.
3. An API token with Tunnel Edit, Access: Apps and Policies Edit and DNS Edit for this domain.
4. Write down: the Account ID, the Zone ID, the team name and the e-mail addresses that may sign in.

On the server you need Docker with the Compose plugin, Python 3.11 or newer, git and Terraform. The installer checks for them first and tells you how to install what is missing. It installs nothing itself.

## The short way: three commands

```bash
git clone https://github.com/Rahola/agent-suite.git ~/agent-suite && cd ~/agent-suite
export CLOUDFLARE_API_TOKEN=...      # type it in this terminal; it is not stored anywhere
install/install.sh                   # asks its questions, shows the Cloudflare plan, waits for you to type 'apply'
```

The installer takes nine steps. Each one checks what is already done, so after an error you fix the cause and run the same command again.

| Step | What happens | What you do |
|---|---|---|
| 1. Preflight | It checks the OS, Docker and Compose, Python, Terraform, the disk and port 8101 | Install what it names as missing |
| 2. Installation | `~/runtimes/agent-suite` with its own venv and the packages. It is kept outside the checkout because it holds keys and state | Nothing |
| 3. Keys | It makes the release, pipeline and approver keys in `keys/`. The private halves are mode 600 and never printed | Nothing |
| 4. The farm | It asks for the domain, the Cloudflare ids, the team, who may sign in, the model, and whether to run the studio. The answers are written to `install.answers`, from which it writes `farm.yaml` and `studio.yaml` | Answer the questions |
| 5. Images | It builds the reference agent's bundle and the runtime, agent and studio images | Nothing |
| 6. Cloudflare | It renders the farm, then runs `terraform plan`. It **refuses** a plan that changes or deletes anything that already exists | Read the plan, then type `apply` |
| 7. Secrets | It fills `farm/.env` (mode 600): it generates the bearer tokens, reads the tunnel token and the studio's audience tag from Terraform, and asks for API keys without echo | Type in your model's API key |
| 8. Start and verify | It runs `docker compose up -d`, then `agent-ops farm check`, then the studio's health check. It checks **from outside** that every hostname asks for sign-in first. Then it starts the hourly timer | Approve `sudo chown` and `loginctl enable-linger` if it asks |
| 9. Summary | It lists the URLs, what it created, and what to back up | Back up `keys/`, `farm/.env` and `farm/cloudflare/terraform.tfstate` |

To install without questions, put the non-secret answers in a file: copy `install/answers.example`, fill it in, and keep it outside the repository. Then run `install/install.sh --answers my.answers`. Secrets are not read from that file: the installer asks for them, or takes them from environment variables of the same name.

`install/install.sh --dry-run` prints every command and changes nothing. `install/install.sh --skip-cloudflare` stops before Terraform. Run it again without `--skip-cloudflare` once you have the token.

## With a coding agent

A coding agent (Claude Code, Mistral Vibe or another) on the server can run the installer, read the errors and fix them. It follows [skills/operations/local-server-install](../skills/operations/local-server-install/SKILL.md), which says:
- what it may do itself;
- where it must stop and ask you;
- how it verifies each step;
- how it rolls back.

**Safety first:**

- **Keep command approval on.** Membership in the docker group is effectively root.
- **Set secrets yourself, in the terminal:** `export CLOUDFLARE_API_TOKEN=...` before you start the agent, and the API keys when the installer asks. The agent never reads `farm/.env` or the keys.
- **Nothing that costs money or touches Cloudflare happens without you.** The installer waits for you to type `apply` itself, so the agent cannot confirm it for you.

**Start the agent in the checkout** and give it this message, with your values in the brackets:

```text
Read AGENTS.md and skills/operations/local-server-install/SKILL.md. Then follow the skill
and install this repository on this server.

My values (not secret):
- domain [example.dev], Cloudflare Account ID [...], Zone ID [...], Zero Trust team [...]
- who may sign in: [you@example.com]
- the first agent's model: [mistral:mistral-small-latest], studio: [yes]
- existing DNS records the farm must not take: [www, mail, ...]

I have exported CLOUDFLARE_API_TOKEN in this terminal. I will type the API key and confirm the
Cloudflare plan myself when the installer asks. Stop and ask me before anything the skill says to ask about.
```

With Claude Code in this repository the skill is already available (`.claude/skills/`). For another agent, print it with `python tools/skills.py print local-server-install` and paste it at the start of the session.

## Afterwards

| Task | Command |
|---|---|
| Is everything running? | `cd ~/runtimes/agent-suite/farm && set -a && . ./.env && set +a && ~/runtimes/agent-suite/.venv/bin/agent-ops farm check .` |
| What changed for readers of `farm.json` | Since ADR 0020 S6 the studio is listed under `services`, no longer under a `studio` key; `agent-ops farm render` writes it there |
| Update to a newer agent-suite | `git -C ~/agent-suite pull && ~/agent-suite/install/upgrade.sh`: rebuilds the images, re-renders, shows any Cloudflare change for your confirmation, and checks again |
| Stop and remove the containers and the timer | `install/uninstall.sh` (keys, `.env` and the Terraform state stay) |
| Also remove the tunnel, DNS records and Access applications | `install/uninstall.sh --cloudflare`: shows the destroy plan, and you type `destroy` |
| Delete everything, keys included | `install/uninstall.sh --cloudflare --purge`: you type the directory's path |
| Turn on the studio's Build and Define | [The studio's Build and Define](studio-build-and-define.md): the pipeline, the keys, the prices and `studio.yaml`, in six steps |

## Rollback

| What went wrong | Do this |
|---|---|
| The installer stopped | Read its last `error:` line, fix the cause, and run the same command again |
| The Cloudflare plan wanted to change or delete records | It was not applied. Change the clashing `hostname` (portal, agent or studio) in `install.answers`, delete `farm.yaml`, and run again |
| A hostname answered without sign-in | The installer stopped the check. Run `cd farm && docker compose down`, then check the Access applications in Zero Trust |
| An agent is not verified | `cd farm && docker compose logs <agent>`. Most often an API key is missing in `.env`, or the image was not built |
| Remove the farm again | `install/uninstall.sh --cloudflare` |
| A token leaked | See the rollback table in [server-setup.md](server-setup.md#rollback) |
