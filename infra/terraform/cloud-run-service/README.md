# cloud-run-service

One container service on Google Cloud Run. The module creates:

- the service's own service account, which has no role except reading the Secret Manager secrets it is given;
- the service itself, with its environment, its secrets as environment variables, scaling limits, and startup and liveness probes;
- `roles/run.invoker` for each named caller. `allUsers` and `allAuthenticatedUsers` are refused, so the service is never public. To expose it, put a gateway in front.

The module knows nothing of agent-suite. agent-suite's Cloud Run target renders a root that calls it (`agent-factory deploy --target cloudrun`). That root sets `env = { AGENT_MODEL = … }`, the labels and the bundle-digest annotation.

## Use

```hcl
provider "google" {
  project = "demo-project"
  region  = "europe-north1"
}

module "service" {
  source = "./modules/cloud-run-service" # or git::https://github.com/Rahola/agent-suite.git//infra/terraform/cloud-run-service?ref=<release tag>

  name               = "handbook"
  image              = "europe-north1-docker.pkg.dev/demo-project/apps/handbook@sha256:…"
  env                = { LOG_LEVEL = "info" }
  secret_env         = { API_KEY = "handbook-api-key" } # variable => Secret Manager secret id
  project            = "demo-project"
  region             = "europe-north1"
  service_account_id = "svc-handbook"
  invokers           = ["group:team@example.com"]
}
```

Create the secrets first, for example with `gcloud secrets create <id> --data-file=-`. Their values never pass through Terraform.

## Inputs

| Name | Type | Default | Description |
|---|---|---|---|
| `name` | string | | Service name: 1-49 lowercase letters, digits or hyphens |
| `image` | string | | Container image; pin it by digest |
| `env` | map(string) | `{}` | Plain environment variables |
| `secret_env` | map(string) | `{}` | Environment variable => Secret Manager secret id, version `latest` |
| `memory`, `cpu` | string | `"512Mi"`, `"1"` | Container limits |
| `port` | number | `8080` | Port the container listens on |
| `health_path` | string | `"/healthz"` | Path of the startup and liveness probes |
| `labels` | map(string) | `{}` | Labels on the service and its revisions |
| `annotations` | map(string) | `{}` | Annotations on the service |
| `project`, `region` | string | | Where the service runs |
| `service_account_id` | string | | 6-30 characters |
| `service_account_display_name` | string | the service name | |
| `service_account_description` | string | none | |
| `ingress` | string | `INGRESS_TRAFFIC_INTERNAL_LOAD_BALANCER` | Or `INGRESS_TRAFFIC_INTERNAL_ONLY`, `INGRESS_TRAFFIC_ALL` |
| `invokers` | list(string) | `[]` | IAM members allowed to call the service |
| `min_instances`, `max_instances` | number | `0`, `2` | Scaling |
| `concurrency` | number | `4` | Requests one instance handles at a time |
| `request_timeout_s` | number | `300` | Upper bound for one request |
| `deletion_protection` | bool | `true` | |

## Outputs

| Name | Description |
|---|---|
| `url` | Where the service answers. A caller needs an identity token for this audience |
| `service_account` | The service account's e-mail |

## State

The resource names are part of the state:

- `google_service_account.agent`
- `google_secret_manager_secret_iam_member.agent[<variable>]`
- `google_cloud_run_v2_service.agent`
- `google_cloud_run_v2_service_iam_member.invoker[<member>]`

`agent` is a name from the module's first user. It is kept because renaming a resource makes Terraform destroy and recreate it. If you rename one in your copy, move the state first with `terraform state mv 'module.service.google_cloud_run_v2_service.agent' 'module.service.google_cloud_run_v2_service.this'`, or write a `moved` block. `tests/test_infra.py` in agent-suite pins these addresses.

**Upgrading from `modules/cloud-run`.** agent-suite used to render the module under that directory, and passed `model` and `bundle_digest` to it. A re-rendered root passes `env`, `labels`, `annotations` and the service account's display name and description instead, with the same values. Run `terraform init` once and then `terraform plan`; the plan shows no changes.
