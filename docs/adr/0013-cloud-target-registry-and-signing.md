# ADR 0013: Cloud Run target, registry and portal, signed releases

Status: accepted

## Context

The factory could deploy an agent only to a local server. Three things were missing before the pipeline can be used in a real environment:

1. A first cloud target, showing that the same image works on two targets without changes.
2. A view of which agents are running and what they can do (idea: [agent portal](../ideas/agent-portal.md)).
3. Evidence that the image that runs is the one that was tested. Digests noticed a bundle changed by accident but did not stop deliberate forgery.

## Decision

### Cloud Run

1. **The target produces a Terraform root** that calls the module `terraform/cloud-run` shipped with the factory (since ADR 0020: `infra/terraform/cloud-run-service`, still shipped with the factory). The module is copied into the deployment directory, so the directory is self-contained.
2. **Callers are authenticated with their Google identity** (`roles/run.invoker`), not a shared token. Public access (`allUsers`) is blocked both in the factory and in the module's validation.
3. **By default, traffic only from the internal network and through a load balancer.** This fits behind a gateway.
4. **The agent has its own service account** with no rights other than reading its own secrets.
5. **Credentials from Secret Manager.** Terraform refers to the secret's id; the value never passes through Terraform or its state file.
6. **Image by digest.** A Cloud Run deployment rejects an image that is not pinned by digest (`@sha256:`).

### Registry and portal

7. **The registry says what is running, not what is planned.** An entry is created from the deployment description and can be checked against the running agent with the same smoke test. The state is `verified`, `failed` or `unverified`.
8. **The key is the agent and the target**, because the same agent can run in several places.
9. **The portal is a static HTML page** generated from the registry. No server, no JavaScript, every value escaped.
10. **No gateway is built.** It is off-the-shelf technology (Cloudflare Access, a cloud API gateway), as the idea document noted.

### Signing and bill of materials

11. **An SBOM in CycloneDX 1.5 format**: the Debian and Python packages inside the image.
12. **The attestation is an in-toto Statement v1 in a DSSE envelope, signed with an Ed25519 key.** Its subjects are the image's configuration digest and registry digests; its content is the bundle digest, the spec, the policy, the gate result and the SBOM's digest.
13. **A deployment can require an attestation** (`--attestation`, `--public-key`). The signature, the bundle and the image must then match, or the deployment is not written. The key id is stored in the deployment description and the registry.

## Consequences

Good:

- The same image and the same bundle can go to a local server and to Cloud Run; only the target adapter changes.
- The portal shows at a glance the agent's capabilities, exclusions, test results, open manual controls, and whether the running agent matches what was tested.
- A forged attestation, or one made for a different bundle, stops the deployment.
- The formats are standards, so other tools can read them.

Bad:

- **The Cloud Run module has not been run against a real project.** It is validated against the Google provider's schema (`terraform validate`), but `apply` has not been done.
- **Key management is simple**: a key pair as files. For signatures published in registries, Sigstore/cosign is the established way; this implementation covers signing before a registry and without one.
- **The SBOM covers Debian and Python packages**, not for example statically linked binaries.
- **The registry state is momentary**: `verified` says that the agent matched at the time of the check. Continuous monitoring is missing.
- **A local image digest and a registry digest are different things.** The digest of a Cloud Run deployment is found in the attestation only if the attestation was made after the push.

## Alternatives considered

- **cosign directly.** Postponed: it needs an external tool and usually a registry. The attestation format is the same, so moving to it is possible.
- **The portal as a server.** Rejected for now: a static page is enough, and it can be published behind any gateway.
- **A public Cloud Run service with our own token.** Rejected: the platform's own authentication is stronger than a shared secret.
