output "tunnel_token" {
  description = "Token that cloudflared runs with (TUNNEL_TOKEN). Keep it secret."
  value       = data.cloudflare_zero_trust_tunnel_cloudflared_token.farm.token
  sensitive   = true
}

output "urls" {
  description = "Hostname label => public URL."
  value       = { for label, host in local.hostnames : label => "https://${host}" }
}
