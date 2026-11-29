output "tunnel_token" {
  description = "Token that cloudflared runs with (TUNNEL_TOKEN). Keep it secret."
  value       = data.cloudflare_zero_trust_tunnel_cloudflared_token.farm.token
  sensitive   = true
}

output "urls" {
  description = "Hostname label => public URL."
  value       = { for label, host in local.hostnames : label => "https://${host}" }
}

output "aud_tags" {
  description = "Hostname label => the Access application's audience tag, for services that check the Access JWT themselves."
  value       = { for label, app in cloudflare_zero_trust_access_application.route : label => app.aud }
}
