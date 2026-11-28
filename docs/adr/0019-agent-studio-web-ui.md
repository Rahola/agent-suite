# ADR 0019: agent-studio, a web UI over the chain, behind Cloudflare Access

Status: **proposed** (28 Nov 2026). It needs the maintainer's approval before it is accepted. Issue #53.

## Context

Everything in agent-suite is a command today. That suits the people who build agents, but not a demo, and not a reviewer or a user who should not need a terminal. The maintainer sketched one UI with three actions over the existing chain:

- **Define policy** feeds the Policy stage;
- **Define agent** feeds the Spec stage;
- **Use agent** uses a deployed agent.

Build sits between Spec and Run. The UI runs on the local server and is reached through the farm's Cloudflare Tunnel.

The maintainer decided on 28 Nov 2026:

1. Approver keys are held on the server, one per user, for the demo.
2. Drafts use Mistral's low-cost model.
3. The work comes in three PRs.

## Decision

1. **A new package, `agent-studio`.** It is a web server over the existing libraries and adds no logic of its own to the chain.
   - **Imports.** It may import `agent_spec`, `agent_testsuite`, `agent_factory`, `agent_pipeline` and `agent_providers`, and nothing imports it. `tests/test_architecture.py` enforces both.
   - **Agents.** It reaches the agents over their HTTP API, as any caller would.
2. **No framework, no build step.** The server is the standard library's `http.server`, as in the runtime.
   - **Pages are rendered on the server, with no JavaScript.** Every value is HTML-escaped, and a model's answer is shown as text, never as Markdown or HTML. A rendered image link is the exfiltration channel tested by `injection.tool-result-image-exfiltration` (OWASP LLM05).
   - **The Content Security Policy** allows only the studio's own stylesheet and forms that post to the studio: no scripts, images or frames.
3. **Who the user is.** Cloudflare Access signs the user in, and the studio checks the Access JWT itself on every request, never trusting the tunnel alone:
   - the RS256 signature against the team's published keys;
   - the issuer: the team;
   - the audience: the studio's Access application;
   - the expiry.

   The e-mail in the token is the user. A request without a valid token gets 401. A local mode for development binds to 127.0.0.1 only and names its user on the command line.
4. **Writes need the studio's own origin.** A POST whose `Origin` (or, without it, `Referer`) is not the studio's own is refused. The Access cookie is sent with cross-site requests, so this is the CSRF control.
5. **Tokens stay on the server.**
   - **Agent tokens.** The studio calls agents with their run tokens, which it reads from the environment by the names the farm gave them. A browser never sees a token.
   - **Approver keys (PR 2).** They live on the server, one per user, read from the environment by name.

     This is weaker than the CLI flow ([ADR 0015](0015-pipeline-and-run-ledger.md) decision 10): whoever controls the server can approve as anyone. It is acceptable for a demo on the maintainer's own server. The CLI stays the recommended path for real approvals, and a KMS or hardware key is the way to remove the weakness.
6. **What the studio records.** Each action is written to the studio's log as one JSON line: who, which agent, what, and the sha256 of the task text, not the text.
   - The agent's own trace and the approvals log stay the evidence.
   - Recent runs are kept in memory per user and agent, so a restart forgets them.
7. **In the farm.** An optional `studio:` block in the farm file adds:
   - the studio service, from an image that `agent-studio dockerfile` describes, with the rendered farm mounted read-only;
   - a hostname with its own Access application;
   - the run tokens of the farm's agents in the studio's environment.

   Terraform outputs the studio application's audience tag for the studio's `.env`.
8. **Three PRs, in this order.**
   - **PR 1: "Use agent".** The list of agents with their last check, and a page per agent to run a task and read the answer with its trace. A held call links to its approval request.
   - **PR 2: Build.** The pipeline view, approvals with server-side keys, the budget confirmation, the audit package and deploying into the farm.
   - **PR 3: "Define policy" and "Define agent".** Drafts on `mistral:mistral-small-latest` within a budget per draft, with the existing checks shown next to the YAML.

## Consequences

- **The chain stays as it is.** The studio calls the same functions and endpoints as the commands, so a check that refuses on the command line refuses in the UI.
- **Running the studio adds a service.**
  - **Exposure.** It is one more service exposed through the tunnel, guarded by Access and by its own JWT check.
  - **Agent tokens.** It holds every agent's run token, which widens what one compromised service can reach.
  - **Approver keys.** From PR 2 it also holds the approver keys, which is the main reason this setup is for a demo.
- **Answers are plain text.** No Markdown means less formatting in answers, but no link or image in an answer can fetch or send anything.

## Alternatives considered

- **A single-page app with a JSON API.** Rejected for now: it needs a build step and JavaScript, and it widens what the Content Security Policy has to allow. A server-rendered page is enough for a demo.
- **Trusting the tunnel's Access check alone.** Rejected: a misrouted hostname or a local process reaching the port would then act as any user. Checking the JWT costs little.
- **Approvals by the CLI only, from the studio's instructions.** Kept as the recommended path, and the studio will show the command. The server-side keys of decision 5 are the demo's convenience, and are stated as such.
