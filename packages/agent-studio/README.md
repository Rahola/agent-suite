# agent-studio

A web UI over agent-suite, for a demo of the whole chain from a browser ([ADR 0019](../../docs/adr/0019-agent-studio-web-ui.md), issue #53). It runs on the farm's server and is reached through the farm's Cloudflare Tunnel, behind Cloudflare Access.

| UI | Over | What a user can do |
|---|---|---|
| **Use agent** | the farm's agents and their HTTP API | **Agents:** see each one with its last check. **Runs:** run a task and read the answer as plain text with its trace. **Held calls:** see each held call exactly as it would run, and approve or deny it with the `calls` right |
| **Build** | `agent-pipeline`, `agent-factory package` | **Ledger:** see each pipeline's verified ledger. **Actions:** run the pipeline, approve the spec or the agent, confirm the budget, and make the audit package of a done run |
| **Define** | the skills on `mistral:mistral-small-latest` | **Drafts:** draft a policy from governance text, or an agent (spec and tasks) from a need, within a budget per draft. **Checks:** see `validate`, `policy sources --strict`, `lint` and `spec diff` next to the YAML. **Edit and approve.** |

It depends on `agent-spec` and `agent-factory`. Build and Define also use `agent-pipeline`, `agent-testsuite` and `agent-providers` as libraries. Nothing imports it.

## Run it

**Locally, for development.** There is no sign-in, and the server binds to 127.0.0.1 only:

```bash
set -a; . farm/.env; set +a                      # the agents' tokens and the keys' paths, by name
agent-studio serve --farm farm/ --via local --local-user you@example.com --config studio.yaml
# open http://127.0.0.1:8090
```

**In the farm, behind Access.** Add a `studio:` block to the farm file, then render, build the image and apply. `studio:` is a shorthand for the generic `services:` entry that `agent-studio farm-service` prints ([ADR 0020](../../docs/adr/0020-module-structure.md) S6); either form works:

```yaml
studio:
  hostname: studio                                   # https://studio.<domain>, its own Access application
  pass_env: [STUDIO_PIPELINE_KEY, STUDIO_KEY_YOU, MISTRAL_API_KEY]   # the names studio.yaml uses
```

```bash
agent-ops farm render farm.yaml --out farm/
agent-studio dockerfile > Dockerfile.studio && docker build -f Dockerfile.studio -t agentsuite-studio:0.1.0 .   # in agent-suite
mkdir -p farm/studio/keys && cp studio.yaml farm/studio/ && sudo chown -R 10001:10001 farm/studio && chmod 600 farm/studio/keys/*
cd farm/cloudflare && terraform apply && cd ..
# .env: STUDIO_ACCESS_AUD=$(terraform -chdir=cloudflare output -raw studio_aud), and the pass_env values
docker compose up -d
```

On a server installed with `install/install.sh`, [docs/studio-build-and-define.md](../../docs/studio-build-and-define.md) turns on Build and Define in six steps, with [`examples/studio.installed.yaml`](../../examples/studio.installed.yaml).

[`examples/studio.example.yaml`](../../examples/studio.example.yaml) shows the configuration:

- the pipeline public key;
- the pipelines;
- each user's rights, approver name and key variable;
- the drafting model and its budget.

Without a configuration the studio offers only "Use agent".

## Who may do what

A signed-in user who is not listed in `studio.yaml` may only use agents: Build and Define are neither shown nor readable for them. These rights are given per user; `build` or `approve` also lets a user read Build, and `define` lets them read Define:

| Right | Allows |
|---|---|
| `build` | Running a pipeline; making an audit package |
| `approve` | Signing the spec and agent approvals and the budget confirmation with the key named by `key_env`, as the `approver` named in the pipeline |
| `calls` | Approving or denying held tool calls of the agents listed under `calls` |
| `define` | Drafting, editing and approving policies and agents in the workspace |

## Security

- **Who the user is.** Every request carries Cloudflare Access's JWT (`Cf-Access-Jwt-Assertion`). The studio checks it itself: the RS256 signature against the team's published keys, the issuer, the audience (the studio's own Access application) and the expiry. Without a valid token the answer is 401.
- **Writes come only from the studio's own pages.** A POST whose `Origin` (or `Referer`) is not the studio's origin is refused, since Access's cookie travels with cross-site requests.
- **No JavaScript.** The Content Security Policy allows only the studio's stylesheet and forms posting to the studio.
- **Model output is text.** An agent's answer, a draft and the model's notes are shown escaped, never as Markdown or HTML, so a link or an image in them cannot fetch or send anything (OWASP LLM05).
- **Held calls.** The approver sees the exact arguments and their digest, and the model's own words are labelled untrusted. Approving sends the digest that was shown, so only that call can run.
- **Build is the pipeline's code.** Each action is the same library call as the command, so what the command refuses, the studio refuses.
  - **The ledger key.** Every ledger is verified with the configured pipeline public key, never with `ledger.pub` from the run directory.
  - **Keys outside the repository.** A key inside a git repository is refused, as on the command line.
- **The weak point (ADR 0019 decision 5).** Approver keys and approver tokens are held on the server. Whoever controls the server can approve as anyone listed. This is for a demo on your own server; the CLI keeps an approver's key on their own machine.
- **Drafts have a hard cost bound.** The bound counts every character of the prompt as a token, plus the output cap, at the model's price. A draft is refused before anything is sent when:
  - the model has no price in its provider profile;
  - the bound is over `define.budget_eur`.

  The real cost, from the provider's token counts, is recorded with the draft.
- **Drafts also have a daily budget** (`define.daily_budget_eur`, 5 EUR by default). Each draft's upper bound is reserved before the call, so a failed call still counts. The budget can therefore be under-used, but never exceeded.
- **A draft is a proposal.**
  - **Approval needs passing checks.** It is refused while a check fails: a finding is never fixed by loosening a rule.
  - **A widening needs a note.** The note must say why the spec widens what the agent may do compared with its last approval.
  - **Edits clear the approval.** Saving a file clears the approval, and the approval records the sha256 of exactly what was approved.
- **Audit.** Each action is one JSON line on stderr: who, what, and digests rather than texts. Recent runs are kept in memory per user and agent.

## What it does not do yet

- **Deploying into the farm** stays a command. It runs Docker and Terraform on the host, which the studio container does not reach.
- **Workspace approvals are not pipeline approvals.** An approved spec in the workspace is a reviewed proposal; copy it into a pipeline to build and approve it there with signed approvals.
- **Workspace approvals are records, not signatures.** They show who approved which digest, but anyone who can write the workspace can change them.
