# ADR 0016: A release needs an approved, signed run ledger

Status: **accepted** (28 Nov 2026). The maintainer accepted it as written. Issue #43.

## Context

[ADR 0015](0015-pipeline-and-run-ledger.md) made stages 4-6 a declared pipeline with a signed run ledger: the static checks, the spec approval, the build and its gate, the behaviour tests and the agent approval. The release side is older ([ADR 0013](0013-cloud-target-registry-and-signing.md)):

- `agent-factory attest` signs an in-toto statement that binds an image to a bundle that passed its gate.
- `deploy` and the farm check that statement.

Nothing tied a release to the run that approved the agent. A bundle built by hand, or one from a run that was never approved, could be attested and deployed. ADR 0015 named this as the next step: the release stage (7) should refuse a ledger whose signatures do not verify.

## Decision

1. **The release statement can carry the run.** `agent-factory attest IMAGE --bundle B --key K --ledger RUN_DIR --ledger-key PIPELINE_PUB` verifies the run before it signs. The statement's predicate then gets a `ledger` block:
   - the run id and the subject;
   - the sha256 of `ledger.json`;
   - the pipeline key id;
   - for each approval in the latest revisions: the stage, the revision, who approved, when, and the approver's key id.
2. **What the check requires.** Every condition below must hold; each one that fails is named and nothing is signed.
   - **The signature.** The ledger's signature verifies with the pipeline public key given on the command line. `ledger.pub` from the run directory is not trusted for a release, and a key given from inside the run directory is refused.
   - **The run is `done`.** Every stage's latest revision is `passed` or `approved`.
   - **Nothing recorded has changed.** Every input, output, evidence and approved file still has its digest. The pipeline file is found through the run's `pipeline.path`, and is trusted only if its name and digest match the ledger.
   - **It is the run's bundle.** The bundle being attested has the same manifest digest as the one the run's latest `build` revision wrote.
   - **The agent approval covers it.** When the pipeline has a `behaviour` stage, its approval lists that bundle.
3. **Deployment can require it.**
   - `deploy --require-ledger` and the farm file's `require_ledger: true` refuse an attestation without a `ledger` block. This is opt-in in v0.1, so existing deployments keep working, and a later version can make it the default.
   - The block's presence alone rests on the release key: whoever holds that key can sign a statement naming any run. So `deploy --ledger RUN_DIR --ledger-key PIPELINE_PUB`, and an agent's `ledger:` with the farm's `ledger_key:`, check the named run again against its signed ledger, with the same checks as `attest`. The run id, the ledger digest and the pipeline key id must match the statement.
   - The deployment record says whether the run was checked against the ledger.
4. **Where the code lives.** Ledger signature verification moves from `agent_pipeline.signing` to `agent_factory.ledger`. The factory needs it, and it may not import the pipeline. `agent-pipeline` imports it from there, so the package boundaries stay one-way. `agent-spec` stays free of cryptography.

## Consequences

- **The chain is closed.** A release statement with a `ledger` block names the approved run behind it, and a deployment that requires it cannot run an agent that skipped the approvals.
- **The trust root is the pipeline's public key.** Whoever holds the pipeline key and an approver key can still produce a whole run (ADR 0015 decision 10).
- **What a forger needs.** At attest time a forged release needs all three keys: pipeline, approver and release. At deploy time this holds only when the deployment checks the run against its ledger (`--ledger`). With `--require-ledger` alone, the release key alone can name a run.
- **Not covered by the check.** The image itself is still matched only by digest, as before. The check also does not re-run anything: it trusts the signed ledger and the digests.

## Alternatives considered

- **A new `agent-pipeline release` stage that calls the factory.** Rejected for v0.1: release keys and deployment targets belong to the factory, and an operator may release without the pipeline installed.
- **Copying the ledger into the bundle.** Rejected: the bundle is built before the agent approval, so it cannot contain it.
