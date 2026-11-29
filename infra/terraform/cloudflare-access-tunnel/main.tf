# A Cloudflare Tunnel to a set of origin services. Every hostname is an Access
# application that admits only the allowed e-mail addresses, and cloudflared refuses
# requests that do not carry that application's Access token, so a route can never
# be public.
#
# The resource names (`farm`, `route`, `allowed`) are part of the Terraform state:
# renaming one makes Terraform destroy and recreate it, which for the tunnel issues a
# new token. See README.md before changing them.

locals {
  hostnames = { for label, service in var.routes : label => "${label}.${var.domain}" }
}

resource "cloudflare_zero_trust_access_policy" "allowed" {
  account_id       = var.account_id
  name             = "${var.tunnel_name}: allowed users"
  decision         = "allow"
  session_duration = var.session_duration
  include          = [for email in var.allowed_emails : { email = { email = email } }]
}

resource "cloudflare_zero_trust_access_application" "route" {
  for_each = local.hostnames

  account_id           = var.account_id
  name                 = "${var.tunnel_name}: ${each.key}"
  type                 = "self_hosted"
  domain               = each.value
  destinations         = [{ type = "public", uri = each.value }]
  session_duration     = var.session_duration
  app_launcher_visible = true
  policies             = [{ id = cloudflare_zero_trust_access_policy.allowed.id, precedence = 1 }]
}

resource "cloudflare_zero_trust_tunnel_cloudflared" "farm" {
  account_id = var.account_id
  name       = var.tunnel_name
  config_src = "cloudflare"
}

resource "cloudflare_zero_trust_tunnel_cloudflared_config" "farm" {
  account_id = var.account_id
  tunnel_id  = cloudflare_zero_trust_tunnel_cloudflared.farm.id
  config = {
    ingress = concat(
      [for label, service in var.routes : {
        hostname = local.hostnames[label]
        service  = service
        origin_request = {
          access = {
            required  = true
            team_name = var.team_name
            aud_tag   = [cloudflare_zero_trust_access_application.route[label].aud]
          }
        }
      }],
      [{ service = "http_status:404" }],
    )
  }
}

resource "cloudflare_dns_record" "route" {
  for_each = local.hostnames

  zone_id = var.zone_id
  name    = each.value
  type    = "CNAME"
  content = "${cloudflare_zero_trust_tunnel_cloudflared.farm.id}.cfargotunnel.com"
  proxied = true
  ttl     = 1
  comment = coalesce(var.dns_comment, "tunnel ${var.tunnel_name}")
}

data "cloudflare_zero_trust_tunnel_cloudflared_token" "farm" {
  account_id = var.account_id
  tunnel_id  = cloudflare_zero_trust_tunnel_cloudflared.farm.id
}
