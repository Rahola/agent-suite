# One agent on Google Cloud Run. Generated deployments call this module; edit the
# module in agent-factory, not the copy in a deployment directory.

locals {
  labels = {
    "agent"      = var.name
    "managed-by" = "agent-factory"
  }
}

# The agent's own identity, with no roles beyond reading its secrets.
resource "google_service_account" "agent" {
  project      = var.project
  account_id   = var.service_account_id
  display_name = "Agent ${var.name}"
  description  = "Runs agent ${var.name}, bundle ${var.bundle_digest}"
}

resource "google_secret_manager_secret_iam_member" "agent" {
  for_each  = var.secret_env
  project   = var.project
  secret_id = each.value
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.agent.email}"
}

resource "google_cloud_run_v2_service" "agent" {
  project             = var.project
  name                = var.name
  location            = var.region
  ingress             = var.ingress
  deletion_protection = var.deletion_protection
  labels              = local.labels
  annotations = {
    "agentsuite.io/bundle-digest" = var.bundle_digest
  }

  template {
    service_account                  = google_service_account.agent.email
    max_instance_request_concurrency = var.concurrency
    timeout                          = "${var.request_timeout_s}s"
    labels                           = local.labels

    scaling {
      min_instance_count = var.min_instances
      max_instance_count = var.max_instances
    }

    containers {
      image = var.image

      ports {
        container_port = 8080
      }

      env {
        name  = "AGENT_MODEL"
        value = var.model
      }

      dynamic "env" {
        for_each = var.secret_env
        content {
          name = env.key
          value_source {
            secret_key_ref {
              secret  = env.value
              version = "latest"
            }
          }
        }
      }

      resources {
        limits = {
          cpu    = var.cpu
          memory = var.memory
        }
      }

      startup_probe {
        http_get {
          path = "/healthz"
        }
      }

      liveness_probe {
        http_get {
          path = "/healthz"
        }
      }
    }
  }

  depends_on = [google_secret_manager_secret_iam_member.agent]
}

# Callers are named explicitly. Cloud Run checks their Google identity before any
# request reaches the agent; there is no unauthenticated access.
resource "google_cloud_run_v2_service_iam_member" "invoker" {
  for_each = toset(var.invokers)
  project  = var.project
  location = var.region
  name     = google_cloud_run_v2_service.agent.name
  role     = "roles/run.invoker"
  member   = each.value
}
