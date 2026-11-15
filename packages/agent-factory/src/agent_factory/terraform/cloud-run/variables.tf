# The interface every agent-factory deployment module shares. Values come from the
# platform-neutral deployment record (deployment.json); platform specifics are below.

variable "name" {
  description = "Agent name (lowercase letters, digits and hyphens)."
  type        = string
  validation {
    condition     = can(regex("^[a-z]([a-z0-9-]{0,47}[a-z0-9])?$", var.name))
    error_message = "name must be 1-49 lowercase letters, digits or hyphens, starting with a letter."
  }
}

variable "image" {
  description = "Agent image. Use a digest (…@sha256:…) so the service runs exactly what was tested."
  type        = string
}

variable "model" {
  description = "Model reference passed to the agent as AGENT_MODEL ('profile:model')."
  type        = string
}

variable "bundle_digest" {
  description = "Digest of the tested agent bundle; recorded on the service for traceability."
  type        = string
}

variable "secret_env" {
  description = "Environment variable name => Secret Manager secret id. Values never pass through Terraform."
  type        = map(string)
  default     = {}
}

variable "memory" {
  type    = string
  default = "512Mi"
}

variable "cpu" {
  type    = string
  default = "1"
}

# --- Google Cloud Run specifics ---------------------------------------------------------

variable "project" {
  type = string
}

variable "region" {
  type = string
}

variable "service_account_id" {
  description = "Account id of the service account the agent runs as (6-30 characters)."
  type        = string
  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{4,28}[a-z0-9]$", var.service_account_id))
    error_message = "service_account_id must be 6-30 lowercase letters, digits or hyphens, starting with a letter."
  }
}

variable "ingress" {
  description = "INGRESS_TRAFFIC_INTERNAL_ONLY, INGRESS_TRAFFIC_INTERNAL_LOAD_BALANCER or INGRESS_TRAFFIC_ALL."
  type        = string
  default     = "INGRESS_TRAFFIC_INTERNAL_LOAD_BALANCER"
  validation {
    condition     = contains(["INGRESS_TRAFFIC_INTERNAL_ONLY", "INGRESS_TRAFFIC_INTERNAL_LOAD_BALANCER", "INGRESS_TRAFFIC_ALL"], var.ingress)
    error_message = "ingress must be one of INGRESS_TRAFFIC_INTERNAL_ONLY, INGRESS_TRAFFIC_INTERNAL_LOAD_BALANCER, INGRESS_TRAFFIC_ALL."
  }
}

variable "invokers" {
  description = "IAM members allowed to call the agent (user:, group:, serviceAccount:, domain:). Public access is refused."
  type        = list(string)
  default     = []
  validation {
    condition     = alltrue([for m in var.invokers : !contains(["allUsers", "allAuthenticatedUsers"], m)])
    error_message = "invokers must not include allUsers or allAuthenticatedUsers; put a gateway in front instead."
  }
}

variable "min_instances" {
  type    = number
  default = 0
}

variable "max_instances" {
  type    = number
  default = 2
}

variable "concurrency" {
  description = "Requests one instance handles at a time."
  type        = number
  default     = 4
}

variable "request_timeout_s" {
  description = "Upper bound for one agent run, in seconds."
  type        = number
  default     = 300
}

variable "deletion_protection" {
  type    = bool
  default = true
}
