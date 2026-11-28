# agent-studio

A web UI over agent-suite, for a demo of the whole chain from a browser ([ADR 0019](../../docs/adr/0019-agent-studio-web-ui.md), issue #53). It runs on the farm's server and is reached through the farm's Cloudflare Tunnel, behind Cloudflare Access.

| UI | Over | Status |
|---|---|---|
| **Use agent** | the farm's agents and their HTTP API | PR 1: agent list with the last check; run a task; the answer as plain text with its trace; a held call links to its approval request |
| **Build** | `agent-pipeline`, `agent-factory package`, deploy | PR 2 |
| **Define policy**, **Define agent** | the skills on Mistral's low-cost model, with `lint`, `risk check`, `spec diff` | PR 3 |

Depends on `agent-spec` and `agent-factory`. Nothing imports it.

## Run it

**Locally, for development.** There is no sign-in, and the server binds to 127.0.0.1 only:

```bash
set -a; . farm/.env; set +a                      # the agents' run tokens, by the names the farm gave them
agent-studio serve --farm farm/ --via local --local-user you@example.com
# open http://127.0.0.1:8090
```

**In the farm, behind Access.** Add a `studio:` block to the farm file, render, and apply Terraform:

```yaml
studio:
  hostname: studio          # https://studio.<domain>, with its own Access application
```

```bash
agent-factory farm render farm.yaml --out farm/
docker build -t agentsuite-studio:0.1.0 -f <(agent-studio dockerfile) .      # in the agent-suite checkout
cd farm/cloudflare && terraform apply && cd ..
# put STUDIO_ACCESS_AUD=$(terraform -chdir=cloudflare output -raw studio_aud) in .env
docker compose up -d
```

## Security

- **Who the user is.** Every request carries Cloudflare Access's JWT (`Cf-Access-Jwt-Assertion`). The studio checks it itself:
  - the RS256 signature against the team's published keys;
  - the issuer;
  - the audience (the studio's Access application);
  - the expiry.

  Without a valid token the answer is 401.
- **Writes come only from the studio's own pages.** A POST whose `Origin` (or `Referer`) is not the studio's origin is refused. This is the CSRF control, since Access's cookie travels with cross-site requests.
- **No JavaScript.** The Content Security Policy allows only the studio's stylesheet and forms posting to the studio.
- **The model's answer is plain text.** It is shown escaped, never as Markdown or HTML, so a link or an image in it cannot fetch or send anything (OWASP LLM05).
- **Tokens stay on the server.** The agents' run tokens come from the environment by name, and a browser never sees them.
- **Audit.** Each run is logged as one JSON line on stderr: who, which agent, the sha256 of the task, held calls and how the run stopped. The task text itself is not logged. Recent runs are kept in memory per user and agent.
