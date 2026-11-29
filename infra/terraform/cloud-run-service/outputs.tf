output "url" {
  description = "Where the service answers. Callers need an identity token for this audience."
  value       = google_cloud_run_v2_service.agent.uri
}

output "service_account" {
  value = google_service_account.agent.email
}
