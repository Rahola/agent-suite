# One container service on Google Cloud Run, with its own service account, secrets
# read from Secret Manager, and named invokers only (no public access).
#
# The resource names (`agent`, `invoker`) are part of the Terraform state; see
# README.md before changing them.

# The service's own identity, with no roles beyond reading its secrets.
resource "google_service_account" "agent" {
  project      = var.project
  account_id   = var.service_account_id
  display_name = coalesce(var.service_account_display_name, var.name)
  description  = var.service_account_description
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
  labels              = var.labels
  annotations         = var.annotations

  template {
    service_account                  = google_service_account.agent.email
    max_instance_request_concurrency = var.concurrency
    timeout                          = "${var.request_timeout_s}s"
    labels                           = var.labels

    scaling {
      min_instance_count = var.min_instances
      max_instance_count = var.max_instances
    }

    containers {
      image = var.image

      ports {
        container_port = var.port
      }

      dynamic "env" {
        for_each = var.env
        content {
          name  = env.key
          value = env.value
        }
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
          path = var.health_path
        }
      }

      liveness_probe {
        http_get {
          path = var.health_path
        }
      }
    }
  }

  depends_on = [google_secret_manager_secret_iam_member.agent]
}

# Callers are named explicitly. Cloud Run checks their Google identity before any
# request reaches the service; there is no unauthenticated access.
resource "google_cloud_run_v2_service_iam_member" "invoker" {
  for_each = toset(var.invokers)
  project  = var.project
  location = var.region
  name     = google_cloud_run_v2_service.agent.name
  role     = "roles/run.invoker"
  member   = each.value
}
