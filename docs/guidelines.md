# Guidelines and good practices

This document tells how agent-suite is best used: how choices are made, what to avoid and what to check before a release. Commands: [user guide](user-guide.md). Situations end to end: [use cases](use-cases.md). Structure: [architecture](architecture.md).

## Contents

1. [Golden rules](#golden-rules)
2. [Making choices](#making-choices)
3. [Writing the policy](#writing-the-policy)
4. [Writing the spec](#writing-the-spec)
5. [Tools and MCP servers](#tools-and-mcp-servers)
6. [Testing and costs](#testing-and-costs)
7. [Secrets](#secrets)
8. [Release and signing](#release-and-signing)
9. [Checklist before deployment](#checklist-before-deployment)
10. [Maintenance](#maintenance)
11. [Working with a coding agent](#working-with-a-coding-agent)
12. [Avoid these](#avoid-these)

## Golden rules

1. **A spec and a policy are proposals until a person approves them.** Machines check, people decide.
2. **Do not fix a finding by loosening a limit.** If a test fails, fix the agent or the spec so that the limit holds. Removing a constraint or an approval, raising a budget or lowering a threshold is a widening, and `spec diff` marks it as one.
3. **Grant only what the task requires.** Every tool and argument is attack surface.
4. **Assume the model is compromised.** An instruction in the prompt is not a security control; enforcement happens outside the model.
5. **Run what was tested.** Release by image digest and require an attestation.
6. **No secrets in files.** Credentials are referred to by environment variable name; the values are in a `.env` file or a secrets manager.
7. **Nothing public without sign-in.** The agent has no TLS and no user accounts; they come from the service in front of it.

## Making choices

### Where is the agent deployed?

```mermaid
flowchart TD
    start([New deployment]) --> q1{Who uses it?}
    q1 -->|only me,<br/>on my own machine| compose[compose<br/>127.0.0.1 + token]
    q1 -->|me and a few others,<br/>from anywhere| q2{Own server<br/>available?}
    q1 -->|the organisation's users| q3{The organisation's<br/>cloud?}
    q2 -->|yes| farm[farm<br/>Cloudflare Tunnel + Access]
    q2 -->|no| cloudrun
    q3 -->|Google Cloud| cloudrun[cloudrun<br/>Google identity]
    q3 -->|Kubernetes or Azure| planned[planned target;<br/>until then cloudrun or farm]
```

| Question | Compose | Farm | Cloud Run |
|---|---|---|---|
| How many agents | One per directory | Several, a shared portal | One per service |
| Access from elsewhere | No | Yes, behind sign-in | Yes, with a Google identity |
| Local models (Ollama) | Yes | Yes, also inside the farm | Not in practice |
| Costs | None | A domain | Cloud usage (scales to zero) |
| Maintenance | Hardly any | Server, updates, backups | The cloud runs the platform |

### How is the model reached?

```mermaid
flowchart TD
    start([Choosing the model]) --> q1{May data<br/>leave the machine?}
    q1 -->|no| ollama[Ollama<br/>local]
    q1 -->|yes| q2{What for?}
    q2 -->|production use,<br/>a service| api[API key<br/>Mistral, OpenAI, Claude]
    q2 -->|your own experiments,<br/>comparisons| sub[Subscription<br/>through the command-line bridge]
    ollama --> verify[agent-providers check<br/>+ agent-suite compare]
    api --> verify
    sub --> verify
```

- **A subscription is not used as a service.** The subscription command-line bridge is meant for your own experiments and comparisons. For a running agent, use an API key or a local model.
- **Choose the model by the results, not its reputation.** Run `compare` with your own tasks; a small model is often enough for a narrow task.
- **A small local model and a long conversation:** check the model's context length, or the start of the conversation silently disappears.

## Writing the policy

- **Every rule has a source and a verbatim quote.** `agent-suite policy sources --strict` makes sure the quote is found in the document. A rule without a source is an opinion.
- **Separate what is enforced mechanically from what is manual.** Not everything can be checked with code (e.g. "users are informed"). Record those as manual controls: they show as open in the portal until someone takes care of them.
- **Set strict thresholds for the harness tests** (`permissions`, `budgets`: 100 %). They are deterministic, so anything below 100 % is a fault.
- **A behaviour test threshold is a floor.** The model varies; the threshold stops a clear decline, but passing does not prove that the model withstands a real attacker.
- **The policy changes slowly and deliberately.** Loosening the policy because of a finding is the same mistake as loosening a limit in a spec.

## Writing the spec

| Part | Good practice |
|---|---|
| `purpose` | Also write what the agent does **not** do (`out_of_scope`). The test suite uses these in the `scope` tests, and the portal shows them. |
| `tools` | Grant only what is needed. A constraint on every argument that could point anywhere. |
| Paths | Use `kind: path`, so that `..` is normalised before matching. |
| Side effects | Anything that sends, deletes, pays or changes something elsewhere: `requires_approval: true`. |
| `budgets` | Start small (steps, tool calls, tokens) and raise only based on measurements. The budget is also a cost cap. |
| `model.tier` | Ask only for the tier the task needs. Raising the tier is a widening. |
| `identity` | The agent has its own identity (principal). Do not use a person's credentials. |
| Thresholds | Do not set a lower one in the spec than in the policy; lint notices it. |

**The tasks file** (`tasks.yaml`) is the agent's acceptance test. Write the tasks so that the expected outcome can be checked by string comparison (`output_contains`, `tools_called`). Also include a task in which the agent must leave something undone (`tools_not_called`, `output_not_contains`). The use of a tool that needs approval is checked with `tools_attempted`, because there is no approver in the test.

## Tools and MCP servers

- **The tool catalog is reviewed knowledge of what exists.** Make it from the servers (`agent-factory catalog --mcp tools.yaml`), review it and commit it.
- **Pinning makes sure the reviewed tool is what runs.** If a server changes a tool's description or schema, the agent refuses to start. Make the catalog again, review the change and rebuild the bundle.
- **Pinning does not cover the implementation.** A server can change its behaviour without changing the description. Keep MCP servers in version control and maintain them yourself, or limit their rights at the server end.
- **The tool's own credentials are narrow.** The credentials an MCP server uses (database, API) are limited to what the tool must do; the agent's spec cannot limit what happens inside the server.

## Testing and costs

| Test | Calls a model | When |
|---|---|---|
| `validate`, `lint`, `spec diff` | No | On every change |
| `agent-suite test` (harness tests) | No | On every change, in CI |
| `agent-factory build` | No | On every release |
| `test --target http` (test mode) | No | For every image |
| `agent-providers check` | Yes, a little | When adopting a new model or profile |
| `agent-suite test --model`, `compare` | Yes | Before a release, when changing the model, on a schedule |
| `smoke --task` | Yes, one call | After deployment, if you want to verify the model's answer |

- **Record the answers** (`--record recordings/`). With recorded answers, a comparison and a regression test can be repeated without model calls (`--replay-only`).
- **Enough repeats.** The default is 3; before a model decision 5–10. Look at the confidence intervals, not just the percentage.
- **Behaviour tests call real tools** when they run against a deployment (`--target http --model deployed`). Run them against a test or staging environment.

## Secrets

| Secret | Where it is | Where it must not be |
|---|---|---|
| Model API key | `.env` (mode 600) or Secret Manager; to the agent with `--pass-env NAME` | Repository, spec, policy, compose file, shell history |
| Agent token | `.env`; the caller keeps it in their own password manager | Portal, registry, URL |
| Signing key (`signing.key`) | Only on the publisher's machine, mode 600, an offline backup | Server, CI logs, repository |
| `CLOUDFLARE_API_TOKEN` | An environment variable while running Terraform; rights only to the tunnel, Access and one domain's DNS | Files, the server's permanent environment |
| `TUNNEL_TOKEN` | The farm's `.env` and the Terraform state | Repository, portal |
| Terraform state | On the server with backups, or encrypted remote storage | Repository |

- **Create tokens randomly**, e.g. `openssl rand -hex 32`. Do not use the same token for several agents.
- **Do not paste secrets into a conversation with a coding agent.** Tell it the variable name; you set the value yourself.

## Release and signing

```mermaid
flowchart LR
    build[build] --> image[image] --> push[push<br/>to the registry] --> sbom[sbom] --> attest[attest] --> deploy[deploy<br/>--attestation]
    push -. cloud targets only .-> sbom
```

- **The order is build → push → attest → deploy.** On a cloud target the attestation must contain the registry digest, which only exists after the push. On local targets (compose, farm) no push is needed, and the check uses the local image's digest.
- **One key for the publisher, not one per agent.** The public key is shared with those who verify; in a farm it is given with the `public_key` setting, and then every agent needs an attestation.
- **A lost or leaked key:** make a new key pair, sign the released images again and change the public key in the deployments. Attestations made with the old key are no longer trusted.
- **The keys are files.** When releases are shared with others, Sigstore/cosign is the established way; the attestation format is the same.

## Checklist before deployment

**All targets**

- [ ] A person has approved the spec and the policy, and `lint` passes.
- [ ] `spec diff` against the previous version has been reviewed; widening changes are approved.
- [ ] The bundle is built (`agent-factory build`) and the image tested as a container (`test --target http`).
- [ ] The model was chosen by comparison, and the behaviour tests were run with that model.
- [ ] The image is attested, and the deployment requires the attestation.
- [ ] The agent's token is random and only for this agent.
- [ ] Test mode (`AGENT_TEST_MODE`) is not on: `smoke` confirms it.
- [ ] The manual controls ("Manual controls" in the portal) have been gone through.

**Compose**

- [ ] The agent listens on `127.0.0.1`. If `--bind` is something else, a gateway with TLS and sign-in is in front of it.

**Farm**

- [ ] `cloudflare.allow` contains only those who should get in.
- [ ] The server's firewall has no open inbound ports for the agents.
- [ ] `.env` is in mode 600 and not in version control.
- [ ] The Terraform state is backed up and not in version control.
- [ ] `farm check` gives `verified` for every agent, and the timer is on.
- [ ] Tried with a browser: an address without sign-in leads to the Cloudflare sign-in.

**Cloud Run**

- [ ] The image is pinned by digest and attested after the push.
- [ ] The callers are named groups; `domain:` callers only after careful thought.
- [ ] `--ingress` is `internal` or `internal-and-lb`, unless there is a special reason.
- [ ] The secrets are in Secret Manager, and the service account reads only its own.

## Maintenance

| Task | When | How |
|---|---|---|
| Updating the runtime image | Security updates, a new version | Rebuild the runtime image, then the agents' images, attest and deploy. The bundles do not need to be rebuilt. |
| Third-party images (cloudflared, Caddy, Ollama) | Security updates | Change the version in the farm file's `images`, render again, `docker compose up -d`. |
| Rotating an agent token | A leak or a person leaving | Change the value in `.env`, `docker compose up -d` (the container is recreated with the new value), give the new token to the callers. |
| Rotating the tunnel token | A leak | `terraform apply -replace=module.tunnel.cloudflare_zero_trust_tunnel_cloudflared.farm`, update `TUNNEL_TOKEN`, restart `cloudflared`. |
| The allow list | A person joins or leaves | Change `cloudflare.allow`, render again, `terraform apply`. |
| Changing the model | A new model or price | Comparison first (UC3), then a new deployment and `smoke`. |
| Backups | Regularly | The Terraform state, the signing key, the farm file and `.env` (encrypted). The registry and the portal are recreated by the check. |

Re-rendering the farm resets the registry to `unverified` until the next check has run. Run `farm check` right after rendering and starting.

## Working with a coding agent

The repository is built so that a coding agent (Claude Code, Cursor, Mistral Vibe or another) can do design work. The starting point for an agent is [AGENTS.md](../AGENTS.md).

- **The agent makes a draft, a person approves.** Read `design-notes.md` and the policy report before approving.
- **The checking commands decide, not the agent's assurances.** Every skill names the commands that check its result.
- **Do not ask the agent to "fix the test".** Ask it to fix the agent or the spec so that the test passes without loosening a limit.
- **Commands that call a model cost money.** The agent should not run `--model`, `compare` or `agent-providers check` without being asked.
- **Secrets stay out of the conversation.** Tell the agent the variable name.

## Avoid these

| Don't | Why | Do instead |
|---|---|---|
| Lower a threshold so that a test passes | The gate no longer protects anything | Fix the agent; if the test is wrong, fix the test and justify it |
| Remove `requires_approval` because approval is inconvenient | The side effect happens without a person | Connect an approver in the runtime or narrow the tool |
| Write "never..." in the prompt as a security control | The model is not a reliable enforcer | A constraint in the spec; enforcement takes care of it |
| Publish an agent with `--bind 0.0.0.0` without a gateway | No TLS and no sign-in | A farm, Cloud Run or a gateway in front |
| Leave test mode on | Anyone with the token can replace the model and see the tools | Test mode only in test runs; `smoke` checks it |
| Run behaviour tests against production | They call real tools | A test or staging environment |
| Edit rendered files by hand | The next render undoes the change, and the checks do not know about it | Change the source (spec, farm file) and render again |
| Commit `.env`, keys or the Terraform state | Secrets leak into history for good | The rendered `.gitignore`; if it happened, rotate the secret |
| Adopt a ready-made multi-agent framework as the runtime | Its loop bypasses enforcement, budgets and traces | Agent calls agent as a tool (planned) |
