variable "name" {
  description = "Service name (lowercase letters, digits and hyphens)."
  type        = string
  validation {
    condition     = can(regex("^[a-z]([a-z0-9-]{0,47}[a-z0-9])?$", var.name))
    error_message = "name must be 1-49 lowercase letters, digits or hyphens, starting with a letter."
  }
}

variable "image" {
  description = "Container image. Use a digest (…@sha256:…) so the service runs exactly what was tested."
  type        = string
}

variable "env" {
  description = "Plain environment variables (name => value). Put secrets in secret_env instead."
  type        = map(string)
  default     = {}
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

variable "port" {
  description = "Port the container listens on."
  type        = number
  default     = 8080
}

variable "health_path" {
  description = "HTTP path of the startup and liveness probes."
  type        = string
  default     = "/healthz"
}

variable "labels" {
  description = "Labels on the service and its revisions."
  type        = map(string)
  default     = {}
}

variable "annotations" {
  description = "Annotations on the service."
  type        = map(string)
  default     = {}
}

# --- Google Cloud Run specifics ---------------------------------------------------------

variable "project" {
  type = string
}

variable "region" {
  type = string
}

variable "service_account_id" {
  description = "Account id of the service account the service runs as (6-30 characters)."
  type        = string
  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{4,28}[a-z0-9]$", var.service_account_id))
    error_message = "service_account_id must be 6-30 lowercase letters, digits or hyphens, starting with a letter."
  }
}

variable "service_account_display_name" {
  description = "Display name of the service account. Default: the service name."
  type        = string
  default     = null
}

variable "service_account_description" {
  type    = string
  default = null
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
  description = "IAM members allowed to call the service (user:, group:, serviceAccount:, domain:). Public access is refused."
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
  description = "Upper bound for one request, in seconds."
  type        = number
  default     = 300
}

variable "deletion_protection" {
  type    = bool
  default = true
}
