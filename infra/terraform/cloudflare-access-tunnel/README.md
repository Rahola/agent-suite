# cloudflare-access-tunnel

A Cloudflare Tunnel to a set of origin services, with every hostname behind Cloudflare Access. Only the listed e-mail addresses can sign in. cloudflared also refuses any request without that hostname's Access token, so a route can never be public, even if someone points DNS at the tunnel some other way.

The module knows nothing of agent-suite. agent-suite's farm renders a root that calls it (`agent-factory farm render`), but any project can use it.

## Use

```hcl
terraform {
  required_providers {
    cloudflare = { source = "cloudflare/cloudflare", version = "~> 5.0" }
  }
}

provider "cloudflare" {} # CLOUDFLARE_API_TOKEN: Tunnel: Edit, Access: Apps and Policies: Edit, DNS: Edit

module "tunnel" {
  source = "./modules/cloudflare-access-tunnel" # or git::https://github.com/Rahola/agent-suite.git//infra/terraform/cloudflare-access-tunnel?ref=<release tag>

  account_id     = "0123456789abcdef0123456789abcdef"
  zone_id        = "fedcba9876543210fedcba9876543210"
  domain         = "example.dev"
  team_name      = "example"
  tunnel_name    = "home"
  routes         = { portal = "http://portal:8080", wiki = "http://wiki:3000" }
  allowed_emails = ["you@example.com"]
}
```

After `terraform apply`, run cloudflared beside the services with `TUNNEL_TOKEN=$(terraform output -raw tunnel_token)`. The tunnel's configuration is kept in Cloudflare (`config_src = "cloudflare"`), so cloudflared needs nothing else.

Copying the module into your root, as agent-suite does, lets `terraform init` work offline and pins exactly what you reviewed. A `git::…?ref=` source keeps a single copy, but `terraform init` then needs the network.

## Inputs

| Name | Type | Default | Description |
|---|---|---|---|
| `account_id` | string | | Cloudflare account id (32 hex characters) |
| `zone_id` | string | | Zone id of the domain the hostnames live under |
| `domain` | string | | The zone's domain, e.g. `example.dev` |
| `team_name` | string | | Zero Trust team name, the `<team>` in `<team>.cloudflareaccess.com` |
| `tunnel_name` | string | | Name of the tunnel, and prefix of the Access applications |
| `routes` | map(string) | | Hostname label => origin service as cloudflared reaches it. At least one; each key one DNS label |
| `allowed_emails` | list(string) | | Who may sign in; at least one |
| `session_duration` | string | `"24h"` | How long a sign-in lasts |
| `dns_comment` | string | `"tunnel <tunnel_name>"` | Comment on each DNS record |

## Outputs

| Name | Description |
|---|---|
| `tunnel_token` | The token cloudflared runs with. Sensitive |
| `urls` | Hostname label => `https://` URL |
| `aud_tags` | Hostname label => the Access application's audience tag, for an origin that checks the Access JWT itself |

## State

The Terraform state holds the tunnel token, so keep it out of git and back it up.

The resource names are part of the state:

- `cloudflare_zero_trust_tunnel_cloudflared.farm`
- `cloudflare_zero_trust_tunnel_cloudflared_config.farm`
- `cloudflare_zero_trust_access_policy.allowed`
- `cloudflare_zero_trust_access_application.route[<label>]`
- `cloudflare_dns_record.route[<label>]`

`farm` is a name from the module's first user. It is kept because renaming a resource makes Terraform destroy and recreate it, and a new tunnel comes with a new token. If you do rename one in your copy, move the state first, for example:

```sh
terraform state mv 'module.tunnel.cloudflare_zero_trust_tunnel_cloudflared.farm' 'module.tunnel.cloudflare_zero_trust_tunnel_cloudflared.this'
terraform state mv 'module.tunnel.cloudflare_zero_trust_tunnel_cloudflared_config.farm' 'module.tunnel.cloudflare_zero_trust_tunnel_cloudflared_config.this'
```

You can also write a `moved { from = … to = … }` block in the module. `tests/test_infra.py` in agent-suite pins these addresses.

**Upgrading from `modules/cloudflare-tunnel`.** agent-suite used to render the module under that directory. The new path changes only the module's `source`, not any address, so run `terraform init` once and then `terraform plan`; the plan shows no changes.
