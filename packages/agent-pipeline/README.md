# agent-pipeline

The pipeline runner ([ADR 0015](../../docs/adr/0015-pipeline-and-run-ledger.md)). It reads a pipeline file (`kind: Pipeline`), runs its stages in order, and keeps the run's state and evidence in a **signed run ledger** (`ledger.json` + `ledger.json.sig`) in the run directory.

This version runs stage 4, **`static`**. `build` comes with #25, `behaviour` with #26, and `approve` / `confirm-budget` with #27.

## Commands

```bash
agent-factory keygen --out ~/keys/pipeline           # once; keep the key outside any repository
agent-pipeline run examples/pipeline.example.yaml --run-dir runs/handbook --signing-key ~/keys/pipeline/signing.key
agent-pipeline status runs/handbook                  # readable table
agent-pipeline status runs/handbook --json --public-key ~/keys/pipeline/signing.pub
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

## Re-runs and staleness

The stage's inputs (the pipeline file, spec, policy, catalog and sources) are recorded with their sha256. Running again with unchanged inputs does not run the checks again: the runner reports the recorded result. One changed byte makes the stage, and every later stage, `stale` (approvals included), and the stage runs again as a new revision. A revision left `running` by an interrupted run is recorded as `failed` and run again.

## Signing

After every write the runner signs the exact bytes of `ledger.json` with the pipeline's Ed25519 key (a DSSE envelope, the factory's signing reused) into `ledger.json.sig`, and keeps the public half beside it as `ledger.pub`.

- `run` refuses a ledger whose signature is missing, does not verify, or was made with another key (exit 2). It does not repair or overwrite it.
- `status` verifies before it prints anything. Without `--public-key` it uses `ledger.pub` from the run directory, which proves only that the ledger was not changed after signing; give `--public-key` to check it against a key you trust.
- A signing key inside a git repository is refused.

## Package boundaries

May import `agent-spec`, `agent-testsuite` and `agent-factory`; nothing imports it (`tests/test_architecture.py`).
