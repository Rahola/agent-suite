variable "account_id" {
  description = "Cloudflare account id."
  type        = string
  validation {
    condition     = can(regex("^[0-9a-f]{32}$", var.account_id))
    error_message = "account_id must be a 32-character Cloudflare id."
  }
}

variable "zone_id" {
  description = "Zone id of the domain the hostnames live under."
  type        = string
  validation {
    condition     = can(regex("^[0-9a-f]{32}$", var.zone_id))
    error_message = "zone_id must be a 32-character Cloudflare id."
  }
}

variable "domain" {
  description = "The zone's domain, e.g. example.dev."
  type        = string
}

variable "team_name" {
  description = "Zero Trust team name; cloudflared checks that each request carries an Access token issued by this team."
  type        = string
  validation {
    condition     = can(regex("^[a-z0-9][a-z0-9-]*$", var.team_name))
    error_message = "team_name must be the Zero Trust team name (the <team> in <team>.cloudflareaccess.com)."
  }
}

variable "tunnel_name" {
  description = "Name of the tunnel, and prefix of the Access applications."
  type        = string
}

variable "routes" {
  description = "Hostname label => origin service as cloudflared reaches it, e.g. { portal = \"http://portal:8080\" }. Every route gets an Access application."
  type        = map(string)
  validation {
    condition     = length(var.routes) > 0 && alltrue([for label in keys(var.routes) : can(regex("^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$", label))])
    error_message = "routes needs at least one entry, and each key must be a single DNS label."
  }
}

variable "allowed_emails" {
  description = "Who may sign in. Nobody else reaches any route."
  type        = list(string)
  validation {
    condition     = length(var.allowed_emails) > 0 && alltrue([for e in var.allowed_emails : can(regex("^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$", e))])
    error_message = "allowed_emails needs at least one valid address; an empty list would leave every route unprotected or unreachable."
  }
}

variable "session_duration" {
  description = "How long a sign-in lasts."
  type        = string
  default     = "24h"
}

variable "dns_comment" {
  description = "Comment on each DNS record. Default: \"tunnel <tunnel_name>\"."
  type        = string
  default     = null
}
