# agent-pipeline

The pipeline runner ([ADR 0015](../../docs/adr/0015-pipeline-and-run-ledger.md)). It reads a pipeline file (`kind: Pipeline`), runs its stages in order, and keeps the run's state and evidence in a **signed run ledger** (`ledger.json` + `ledger.json.sig`) in the run directory.

This version runs stage 4, **`static`**, and stage 5, **`build`** (without a model). It records signed approvals made with `agent-pipeline approve`. `behaviour` and `confirm-budget` come with #26.

## Commands

```bash
agent-factory keygen --out ~/keys/pipeline           # once; keep the key outside any repository
agent-pipeline run examples/pipeline.example.yaml --run-dir runs/handbook --signing-key ~/keys/pipeline/signing.key
agent-pipeline status runs/handbook                  # readable table
agent-pipeline status runs/handbook --json --public-key ~/keys/pipeline/signing.pub
agent-pipeline approve runs/handbook --stage spec --by "Example Approver" --key ~/keys/me/signing.key \
    [--note "read the grants table"] [--minutes 15]
agent-pipeline run examples/pipeline.example.yaml --run-dir runs/handbook --signing-key ~/keys/pipeline/signing.key  # records it
```

| Exit code | Meaning |
|---|---|
| 0 | done |
| 1 | a stage failed |
| 2 | wrong use or an input error, including a ledger signature that does not verify |
| 3 | waiting for a person (an approval) |
| 4 | the budget ran out (from #26) |

## What `static` does

No agent, no model, no network. The existing checks are called as libraries and each is recorded in the ledger as the equivalent command, its exit code and its findings:

1. `agent-suite validate` of the spec, the policy and the catalog;
2. `agent-suite lint` of the spec against the policy and the catalog;
3. `agent-suite spec diff` against the spec of the last **approved** static revision (a copy kept in `evidence/static/r<n>/`). A widening change fails the stage: it needs a person's approval of a new spec;
4. `agent-suite policy sources --strict`, when the pipeline names source documents.

If every check passes, the stage ends `waiting-approval` and the run exits 3. Otherwise it ends `failed`, nothing after it runs, and the run exits 1.

## What `build` does

The factory's stage 1, `agent-factory build`, called through its library API with the spec, policy, catalog, tasks and tools or MCP config the pipeline names. No model is called.

- **It starts only when the spec is approved.** The latest `static` revision must be `approved` and not `stale`. Otherwise the run stops with `build: not started` and exit 3.
- **The bundle goes into the run directory**, `bundle/r<n>/`. `agent-factory verify <run-dir>/bundle/r<n>` checks it.
- **The ledger records:**
  - the bundle as an output with its sha256;
  - the manifest digest, in the build check's findings and the note;
  - each domain's score against its threshold (`results`);
  - the open manual controls;
  - the input digests.
- **The thresholds are the policy's.** The spec may only raise them. The runner passes the policy file and nothing that could change a threshold.
- **On a failed gate** the stage is `failed`, no bundle is kept, nothing after it runs, and the note names each domain that fell below its threshold, or that the policy requires and did not run. An unexpected error in the build is recorded the same way, as a failed check with the error, and the ledger is still signed.
- **Behaviour thresholds (ADR 0015 decision 12).**
  - When the policy sets a threshold for a behaviour domain and the pipeline has no `behaviour` stage, the build fails: that domain did not run.
  - When the pipeline has a `behaviour` stage, `build` and `behaviour` are one `build --model` call. That comes with #26; until then the runner stops with exit 2 and records nothing.


## Approving

There are two approval points, fixed by the format: `--stage spec` after `static`, and `--stage agent` after `behaviour` (#26). No setting removes them.

`agent-pipeline approve` signs a record of the approval with **your** key, the one listed for your name under `approvers` in the pipeline file. It holds only your key, not the pipeline's, so it does not write `ledger.json`. It writes `approvals/<stage>-r<n>.json` (a DSSE envelope) and changes no other file. The next `agent-pipeline run` verifies the record and records it in the ledger, signed with the pipeline key. Until then `status` lists it under "pending approvals". This keeps the pipeline key and the approvers' keys apart (ADR 0015 decision 10).

The record holds the run, the stage, the revision, `by`, `at`, your user and host names, the optional note and minutes, and the digests of exactly what you approved: the spec for the spec approval; the bundle and the behaviour evidence for the agent approval.

`approve` refuses (exit 2) when:

- `--by` is not a listed approver, or the key is not the one listed for that name;
- the key file is inside a repository;
- the stage is not `waiting-approval` (it is `failed`, `stale`, `running` or already `approved`), or it already has an approval waiting to be recorded;
- a file the revision checked has changed since (run the pipeline again first);
- the pipeline file changed since the last run. `approve` finds the pipeline through `pipeline.path` in the run directory and trusts it only if its digest matches the ledger; give `--pipeline` to name it yourself.

`run` stops with exit 2 when an approval record does not verify with the listed key of the approver it names, for example because it was edited or forged. It does not record an approval whose revision is no longer the one waiting, or whose approved files have changed since. Those no longer approve what is there.

After it is recorded, an approval lapses like any other evidence. If what it approved changes, or the pipeline file changes (for example its `approvers` list), or an approver's public key file is replaced, the stage becomes `stale` and the run stops at the approval again.

**What an approval proves.** It proves that the key listed for that name signed it, and that what it approved has not changed since. It does not prove who held the key. In v0.1, identity is a name and a key file, not proof of a person. Whoever holds both the pipeline key and an approver key on one machine can still produce a whole run.

**Hands-on time (G2).** `--minutes N` reports the hands-on minutes since the previous human action. `status` shows each human action with its time, the wall time and the time spent waiting for a person, and the reported minutes against the target of at most 30 minutes per run besides the approvals and the final review.

## Re-runs and staleness

Each stage's inputs are recorded with their sha256: the pipeline file, spec, policy and catalog for both stages, the sources for `static`, and the tasks and MCP config for `build`. The bundle is recorded as `build`'s output, so a changed bundle also makes `build` stale. Running again with unchanged inputs does not run the checks or the build again: the runner reports the recorded result. One changed byte makes the stage, and every later stage, `stale` (approvals included), and the stage runs again as a new revision. A revision left `running` by an interrupted run is recorded as `failed` and run again.

## Signing

After every write the runner signs the exact bytes of `ledger.json` with the pipeline's Ed25519 key (a DSSE envelope, the factory's signing reused) into `ledger.json.sig`, and keeps the public half beside it as `ledger.pub`.

- `run` refuses a ledger whose signature is missing, does not verify, or was made with another key (exit 2). It does not repair or overwrite it.
- `status` verifies before it prints anything. Without `--public-key` it uses `ledger.pub` from the run directory, which proves only that the ledger was not changed after signing; give `--public-key` to check it against a key you trust.
- A signing key inside a git repository is refused.

## Package boundaries

May import `agent-spec`, `agent-testsuite` and `agent-factory`; nothing imports it (`tests/test_architecture.py`).
