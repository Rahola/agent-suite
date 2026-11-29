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

## The edge

An `Edge` publishes the farm's routes. It does four things:

- `validate` checks its own section of the farm file;
- `render` writes its files, for example a Terraform root or a proxy configuration;
- `compose_services` adds the services it runs inside the farm, such as cloudflared;
- `env_example` adds the `.env.example` lines it needs, including values that exist only after apply.

`identity` returns the `IdentityCheck` for a service that verifies the signed-in user itself: the header, the issuer, the key URL and the audience. `render_edge` checks the routes before any edge sees them. It refuses a route without sign-in, and a label used twice.

`tests/test_edge.py` runs the same tests against the Cloudflare edge and a fake Caddy forward-auth edge, which shows that the interface does not assume Cloudflare.

The old `agent-factory` names hand over to `agent-ops` until 0.3. The factory imports this package only inside that one function, because this package imports the factory (`tests/test_architecture.py`).
