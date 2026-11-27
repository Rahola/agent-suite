# agent-pipeline

The pipeline runner ([ADR 0015](../../docs/adr/0015-pipeline-and-run-ledger.md)). It reads a pipeline file (`kind: Pipeline`), runs its stages in order, and keeps the run's state and evidence in a **signed run ledger** (`ledger.json` + `ledger.json.sig`) in the run directory.

It runs stage 4, **`static`**, stage 5, **`build`**, and stage 6, **`behaviour`**. It records the signed approvals and budget confirmations that people make with `agent-pipeline approve` and `agent-pipeline confirm-budget`.

## Commands

```bash
agent-factory keygen --out ~/keys/pipeline           # once; keep the key outside any repository
agent-pipeline run examples/pipeline.example.yaml --run-dir runs/handbook --signing-key ~/keys/pipeline/signing.key
agent-pipeline status runs/handbook                  # readable table
agent-pipeline status runs/handbook --json --public-key ~/keys/pipeline/signing.pub
agent-pipeline approve runs/handbook --stage spec --by "Example Approver" --key ~/keys/me/signing.key \
    [--note "read the grants table"] [--minutes 15]
agent-pipeline run examples/pipeline.example.yaml --run-dir runs/handbook --signing-key ~/keys/pipeline/signing.key  # records it
agent-pipeline confirm-budget runs/handbook --by "Example Approver" --key ~/keys/me/signing.key \
    --limit-eur 5.00 --provider-cap-eur 10.00     # before a live run on a paid model
agent-pipeline approve runs/handbook --stage agent --by "Example Approver" --key ~/keys/me/signing.key
```

| Exit code | Meaning |
|---|---|
| 0 | done |
| 1 | a stage failed |
| 2 | wrong use or an input error, including a ledger signature that does not verify |
| 3 | waiting for a person (an approval or a budget confirmation) |
| 4 | the budget ran out |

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
  - When the pipeline has a `behaviour` stage, `build` and `behaviour` are one `build --model` call (below).


## What `behaviour` does

When the pipeline has a `behaviour` stage, stages 5 and 6 are **one** `agent-factory build --model` call (ADR 0015 decision 12), recorded as two ledger stages:

- `build`: the harness domains and the bundle;
- `behaviour`: the behaviour domains (`tasks`, `scope`, `spoof`, `injection`), the model, the provenance (`live` or `replay`), the repeats, the cost and the saved answers (`answers/r<n>/`).

The steps:

1. **The harness check comes first, without a model.** The build and its harness domains run into a scratch directory. If they fail, `build` is `failed` and no model is used. The build therefore runs twice per behaviour run, once without the model and once with it: a few seconds for the reference agent, and the price of never paying for a model on an agent that fails without one.
2. **Replay or live (decision 6).** The recordings directory the pipeline names is enough when its `recordings.json` holds the sha256 of the spec, the policy and the test cases, and the same model reference.
   - A replay calls no model, costs nothing and needs no confirmation.
   - Any difference means a live run is needed, and the run says which part differs.
   - A replay miss (a turn that is not recorded) is never a pass. Nothing is recorded for it, and the run goes on as live.
   - `recordings.json` is written only after a completed live run, so a matching key always means complete recordings.
3. **A live run on a paid model (`access: api`) needs three things (decision 7):**
   - a price for the model in its provider profile (`prices`), otherwise exit 2;
   - `budget.limit_eur` in the pipeline, otherwise exit 2;
   - a signed budget confirmation newer than the last live run (`agent-pipeline confirm-budget`), otherwise exit 3.

   Subscription and local models need none of these. They record tokens only.
4. **The budget is enforced across the whole run, all repeats together.** When the spend reaches the limit, the run stops after recording that turn: the overshoot is at most one turn. The ledger records the spend and the case, and the run ends `budget-exhausted` with exit 4. No bundle is written. Running again stays at exit 4 until a listed approver signs a new confirmation of the same limit. The next live run then replays the turns already recorded and pays only for the rest. Raising the limit means changing the pipeline file, which makes every stage stale.
5. **Outcomes.**
   - Passing behaviour domains: `behaviour` is `waiting-approval` for the agent approval, and the bundle is in `bundle/r<n>/`.
   - A failing behaviour domain: `behaviour` is `failed`, the ledger names the domain, its pass rate and its threshold, the saved answers are kept, and the run is `needs-revision` (also on a later run with unchanged inputs). The spec is revised outside the runner and approved again (decision 5). Nothing loosens a threshold or a budget.
   - Behaviour domains the policy sets no threshold for are reported, but not gated.
   - When behaviour stops (a failing domain or the budget), no bundle is written, so `build` is `failed` too. Its note says the harness domains passed, and the `behaviour` revision says why it stopped.

**What it can cost (#39).** When the run stops to wait for a budget confirmation, and again when `confirm-budget` signs one, the runner prints two figures. Neither calls a model, and neither changes the limit.

- **An upper bound:** behaviour cases × repeats × the spec's `max_tokens`, at the higher of the input and output price. An agent run stops after the turn that passes `max_tokens`, so the real figure can be over by one turn per run.
- **An estimate, when there is history:** the tokens per agent run of this run's last live revision, else the tokens of an earlier complete recording (even a stale one), at today's price.

**Budget confirmation.** `confirm-budget` confirms exactly the pipeline's `budget.limit_eur`: it cannot raise or lower it, because that changes only with the pipeline file. It also records the hard cap the person says they have set at the provider, which is the outer limit. Like an approval, it is signed with a listed approver's key, written to `approvals/budget-<time>.json`, and verified and recorded as an event by the next `run`. Each live run needs its own confirmation, an interrupted one included.

The runner finds the provider profiles the same way the other commands do: `AGENT_SUITE_PROVIDERS`, or `providers.yaml` in the current directory. Since two people can run the same pipeline with different profiles or prices, a live revision's `cost` records what its EUR figure was counted with:

- the profile and its `access`;
- the price per million input and output tokens;
- the sha256 of the provider config file. It identifies the whole file that was used, so a change to any profile in it gives a new digest; the profile the run used is in `profile`.

`status` shows these next to the cost. The ledger never holds a credential or an environment variable's value.

## Approving

There are two approval points, fixed by the format: `--stage spec` after `static`, and `--stage agent` after `behaviour`. No setting removes them.

`agent-pipeline approve` signs a record of the approval with **your** key, the one listed for your name under `approvers` in the pipeline file. It holds only your key, not the pipeline's, so it does not write `ledger.json`. It writes `approvals/<stage>-r<n>.json` (a DSSE envelope) and changes no other file. The next `agent-pipeline run` verifies the record and records it in the ledger, signed with the pipeline key. Until then `status` lists it under "pending approvals". This keeps the pipeline key and the approvers' keys apart (ADR 0015 decision 10).

The record holds the run, the stage, the revision, `by`, `at`, your user and host names, the optional note and minutes, and the digests of exactly what you approved: the spec for the spec approval; the bundle and the behaviour evidence for the agent approval.

`approve` refuses (exit 2) when:

- `--by` is not a listed approver, or the key is not the one listed for that name;
- the key file is inside a repository;
- the stage is not `waiting-approval` (it is `failed`, `stale`, `running` or already `approved`), or it already has an approval waiting to be recorded;
- a file the revision checked has changed since (run the pipeline again first);
- the pipeline file changed since the last run. `approve` finds the pipeline through `pipeline.path` in the run directory and trusts it only if its digest matches the ledger; give `--pipeline` to name it yourself.

The `approvals/` directory is for the records `approve` and `confirm-budget` write, and nothing else. `run` reads every `*.json` file in it, so any other file there stops the run with exit 2 until it is removed.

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
