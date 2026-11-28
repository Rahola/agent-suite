# Pipeline slice 1: stages 4-6 with a run ledger

Issue #28 asks for proof that the first slice of the pipeline works end to end, and for a measurement of G2. The baseline is about five hours of hands-on work per run. The target, confirmed by the maintainer, is at most 30 minutes besides the approvals and the final review ([ADR 0015](../adr/0015-pipeline-and-run-ledger.md) decision 11).

There are two parts, and they are at different stages:

| Part | What | Status |
|---|---|---|
| 1. CI, no model cost | The reference agent through `static`, the spec approval, `build`, `behaviour` in replay and the agent approval, with negative cases | **Done.** It replays synthetic recordings until the maintainer commits real ones (below) |
| 2. The real case, locally | The microservices advisor from the [end-to-end run](end-to-end.md) through the slice, with a live behaviour run and measured hands-on time | **Not run yet.** It needs a real model, so it is the maintainer's run |

## 1. In CI

`python tools/pipeline_e2e.py` runs in the `test` job ([ci.yml](../../.github/workflows/ci.yml)). It works in a throwaway directory and changes nothing in the repository.

- **Keys.** It makes two throwaway keys with `agent-factory keygen`: one for the pipeline, and one for a test approver named "CI test approver (throwaway key)". The test approver replaces the example's approver in the copy. No key is ever committed.
- **The slice.** It runs these steps and checks the exit codes:
  1. `run`: `static` passes and waits for the spec approval (exit 3).
  2. `approve --stage spec`.
  3. `run`: `build` and `behaviour` (replay) pass and wait for the agent approval (exit 3).
  4. `approve --stage agent`.
  5. `run`: the run is done (exit 0).
- **The final ledger.** It must have:
  - every stage `passed` or `approved`, each with its input digests;
  - the bundle digest;
  - provenance `replay` and no cost;
  - two signed approvals with their reported minutes;
  - a pipeline signature that verifies with the pipeline's public key.
- **No model call.** Constructing any model fails the run.
- **Negative cases.**
  - A spec changed after its approval makes the approved revisions `stale`, and the run stops at the spec approval again (exit 3).
  - A hand-edited `ledger.json` is refused by `status` and by `run` (exit 2).

**The recordings.**

- **Synthetic, until real ones are committed.** The script first makes recordings with a scripted model. In the copy, the model is renamed to `scripted:e2e` (a local profile), so synthetic recordings can never pass as a real model's evidence. This proves the machinery (replay key, replay without a model, approvals, staleness, signatures), not the agent's behaviour on a real model.
- **Real, once committed.** When `examples/recordings/handbook-assistant/recordings.json` exists, the script replays those recordings instead, under the pipeline's own model reference.
- **When the inputs change.** A change to the spec, the policy or the test cases makes committed recordings insufficient. The CI job then fails and names the part that differs, and the recordings have to be made again. This is deliberate: an old recording is not evidence for a new spec.

### Making the committed recordings (maintainer, once)

One live run of the behaviour domains on the example's model, written to the recordings directory the pipeline names. Only the factory is needed for this, not an approver key:

```bash
# Your provider profile needs the model's price (EUR per million tokens; check the provider's current price list):
#   profiles:
#     mistral:
#       prices:
#         mistral-medium-latest: {input: <EUR>, output: <EUR>}
export AGENT_SUITE_PROVIDERS=~/providers.yaml      # outside the repository; the API key stays in its env variable
agent-factory build examples/reference-agent.yaml --out "$(mktemp -d)/bundle" --force \
    --policy examples/org-policy.yaml --catalog examples/tool-catalog.yaml --tasks examples/reference-tasks.yaml \
    --model mistral:mistral-medium-latest --repeats 3 \
    --recordings examples/recordings/handbook-assistant --budget-eur 2.00
python tools/pipeline_e2e.py      # now replays the real recordings
git add examples/recordings/handbook-assistant
```

**What it can cost.** There are 15 cases × 3 repeats, so 45 agent runs. Each run is bounded by the spec's `max_tokens: 40000`, so the run is bounded by about 1.8 million tokens. With `--budget-eur 2.00` the build stops (exit 4) before it spends more than two euros plus one model turn, and it records what it has so far. Set a hard cap at the provider as well; it is the outer limit.

## 2. The real case, locally (to do)

The maintainer runs the microservices advisor through the slice, with a live behaviour run within an agreed budget. The run directory and the pipeline file stay outside the repository, like the end-to-end run's.

1. **Keys.** Make the pipeline key and your approver key outside the repository:
   ```bash
   agent-factory keygen --out ~/keys/pipeline
   agent-factory keygen --out ~/keys/me
   ```
2. **The pipeline file.** Write a `pipeline.yaml` beside the advisor's spec, policy, catalog and tasks, modelled on [the example](../../examples/pipeline.example.yaml):
   - list yourself under `approvers` with `~/keys/me/signing.pub`, copied next to the pipeline file;
   - set `behaviour.model`, `repeats`, `recordings` and `budget.limit_eur` as agreed.
3. **The provider profile.** Make sure it has the model's price.
4. **Run, approve, confirm, approve.** Report your hands-on minutes since the previous action with `--minutes`:
   ```bash
   agent-pipeline run pipeline.yaml --run-dir runs/slice-1 --signing-key ~/keys/pipeline/signing.key        # static → exit 3
   agent-pipeline approve runs/slice-1 --stage spec --by "<your name>" --key ~/keys/me/signing.key --minutes N
   agent-pipeline run pipeline.yaml --run-dir runs/slice-1 --signing-key ~/keys/pipeline/signing.key        # waits for the budget
   agent-pipeline confirm-budget runs/slice-1 --by "<your name>" --key ~/keys/me/signing.key --limit-eur X --provider-cap-eur Y
   agent-pipeline run pipeline.yaml --run-dir runs/slice-1 --signing-key ~/keys/pipeline/signing.key        # live behaviour
   agent-pipeline approve runs/slice-1 --stage agent --by "<your name>" --key ~/keys/me/signing.key --minutes N
   agent-pipeline run pipeline.yaml --run-dir runs/slice-1 --signing-key ~/keys/pipeline/signing.key        # done
   agent-pipeline status runs/slice-1 --public-key ~/keys/pipeline/signing.pub
   ```
   If behaviour fails, the run is `needs-revision`. Revise the spec, then run, approve and confirm again. That counts towards the hands-on time.
5. **Fill in the results below** from `agent-pipeline status` and `status --json`.

### Results (to fill in after the run)

| | Value |
|---|---|
| Date, model, repeats | |
| Spec revisions needed | |
| Final ledger status | |
| Behaviour pass rates against thresholds | |
| Cost (tokens, EUR) against the budget | |
| Wall time, and time waiting for a person | |
| Hands-on minutes reported (besides approvals and the final review) | |
| **G2: at most 30 minutes** | met / not met, and why |
| What still needed a person | |

## Gaps found so far

Found while building the slice (#24-#27) and this check. Each one is either fixed or opened as an issue:

| # | Gap | Status |
|---|---|---|
| 1 | For a replay, the ledger did not say which recordings were replayed | Fixed here: the recordings directory's digest is behaviour evidence, so it is also covered by the agent approval, and a later change makes the stage stale |
| 2 | The ledger does not record which provider profile and prices a live run's EUR cost was computed with | Fixed in #38: a live revision's cost records the profile, access, price and provider config digest |
| 3 | `confirm-budget` asks for the limit without an estimate of what the run will cost | Fixed in #39: an upper bound and, with history, an estimate, both shown before and when the budget is confirmed |
| 4 | Committed recordings go out of date with every change to the spec, policy or tasks, and the CI job then fails | Documented above; by design, since an old recording is not evidence for a new spec |
| 5 | An approval takes effect only on the next `run`, which is one more command per approval (it keeps the approver's key and the pipeline key apart, ADR 0015 decision 10) | By design; counts towards G2 |
