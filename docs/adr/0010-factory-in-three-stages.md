# ADR 0010: The factory in three stages, with the agent bundle and an OCI image between them

Status: accepted

## Context

The factory must be modular: building the agent, containerising the runtime and deploying develop at different paces and against different targets. Several target platforms are coming (local server, Cloud Run, Kubernetes, Azure), and the runtime may change later.

## Decision

1. **Three stages, two artefacts.** Building the agent produces an agent bundle, containerisation an OCI image, deployment a running agent. A stage only knows the previous stage's artefact.
2. **The agent bundle is a directory with a manifest.** The manifest holds the digest of every file, the bundle's digest and the result of the quality gate. The bundle is reproducible: no timestamps.
3. **A bundle is created only if the gate passes.** The build stage runs lint and the harness tests and writes nothing if they fail.
4. **Every later stage checks the bundle.** Containerisation refuses a modified bundle, and the container refuses to start with one.
5. **A two-layer image.** A shared runtime image with the agent's bundle on top.
6. **The same image for test and production.** Test mode is an environment variable. The test suite runs the same gate against the container over HTTP (`--target http`).
7. **The runtime is behind an adapter.** The factory loads the adapter by name and does not import the runtime.
8. **IaC is Terraform** in the deployment stage. Targets are added one at a time.

## Consequences

Good:

- What was tested is, by digest, the same as what runs.
- Updating the runtime does not require redesigning agents, and changing the target platform does not require a new image.
- Every stage of the pipeline can be run and tested locally without cloud credentials.

Bad:

- **Test mode in the same image is a risk** if it is left on in production: a caller can replace the model with a script. Enforcement still applies, and the card shows the mode, but the deployment stage must make sure test mode is off in production.
- **A digest is not a signature.** The integrity check notices changes but does not stop someone who rewrites the manifest. A cryptographic signature comes later at the image level.
- **The tools are still inside the runtime.** Custom tools need a custom runtime image until tools are separate MCP services.
- **The runtime may now import the model adapters** at the server's entry point. The dependency is one-way, but the package boundaries loosened by one step.

## Alternatives considered

- **One image per agent without a shared base.** Rejected: every security update of the runtime would require a full rebuild of every agent.
- **A separate test image.** Rejected: a different artefact would then be tested than is released.
- **The spec read at run time from an external source.** Rejected: the image digest would then not say what the agent may do.
