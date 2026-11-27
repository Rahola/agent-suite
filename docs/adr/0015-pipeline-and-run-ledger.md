# ADR 0015: The pipeline and the run ledger, v0.1

Status: **accepted** (22 Nov 2026). The maintainer confirmed every decision in a review interview. Decision 10 was changed from the draft: the ledger is signed already in v0.1, by the pipeline and by each approver.

## Context

The process has been run end to end once ([end-to-end report](../demo/end-to-end.md)): governance documents → policy → spec from a need → build gate → behaviour tests. It worked, and the gate stopped an agent that should not be released. But it took about five hours of active work at the machine, the run's state lived in a hand-kept `run-log.md`, and every step was started by hand.

The [productisation plan](../design/productisation/README.md) chose proposal B, a declared pipeline with a run ledger, as the first thing to build ([OI-19](../design/productisation/demand-open-items.md)). Its first slice is stages 4-6: static checks, build and gate, and behaviour tests. The purpose, in the maintainer's words: go from a need to a product decisively, efficiently and in a controlled way, with security, governance and risk management accounted for. The evidence that this was done is the valuable part.

This ADR is the contract that issues #22-#28 build against. It builds on these decided open items: OI-8 (budget), OI-14 (modules), OI-17 (replay), OI-19 (B first) and OI-20 (OCI image and shims).

## Decision

### 1. Modules and stages

Four modules, each ending in a person's approval:

| Module | Stages | Ends with |
|---|---|---|
| Demand | 1 Policy from governance (per organisation, reused), 2 Need | approved need |
| Plan | 3 Spec from need, 4 Static checks | approved spec |
| Build | 5 Build and gate, 6 Behaviour tests | approved agent |
| Run | 7 Sign and release, 8 Deploy, 9 Monitor | running, monitored agent |

- Each module can be run on its own from files.
- The run ledger is the only thing that ties modules together.
- A module boundary is always an approval.
- This slice implements stage 4 and the Build module. It crosses the plan/build boundary on purpose, so that the coupling is tested early.

### 2. `pipeline.yaml` (`kind: Pipeline`)

The file declares the subject, the stages, the model, the budget and who may approve. It does not declare whether there are approvals: the two approval points are fixed by the format. The spec is approved after `static`, and the agent is approved after `behaviour`. No setting removes them.

```yaml
apiVersion: agent-suite/v0.1
kind: Pipeline
metadata:
  name: handbook-assistant
subject:
  spec: examples/reference-agent.yaml
  policy: examples/org-policy.yaml
  catalog: examples/tool-catalog.yaml
  tasks: examples/reference-tasks.yaml
  # tools: my_package.tools:build      # or
  # mcp: tools.yaml
  # sources: [governance/]             # optional: runs `policy sources --strict`
approvers:                             # decision 10
  - name: Roope
    public_key: keys/roope.pub
stages:
  - static
  - build
  - behaviour:
      model: mistral:mistral-medium-latest
      repeats: 3
      recordings: recordings/          # decision 6
      budget:
        limit_eur: 5.00                # decision 7
```

- Paths are relative to the pipeline file.
- Credentials never appear in the file. Profiles name environment variables, as today, and the files here hold public keys only.
- Thresholds are not in the file. They come only from the policy, and the schema has no field that could override them.

### 3. The run ledger (`format: agent-suite/run-v0.1`)

One JSON document per run, `ledger.json`, in the run directory. It is written only by the runner, through the ledger library, and it is signed (decision 10).

- The top level holds the run id, the pipeline file and its digest, the subject's name, the stages and the events.
- Each stage holds a list of revisions.
- A revision is immutable once it is finished. A new revision is added, never overwritten.

| Field | Content |
|---|---|
| `revision` | 1, 2, … per stage |
| `status` | `not-run`, `running`, `passed`, `failed`, `waiting-approval`, `approved`, `stale` |
| `started`, `finished` | UTC times |
| `inputs`, `outputs` | `[{path, sha256}]`, paths relative to the run directory or the pipeline file |
| `checks` | `[{command, exit, findings}]` |
| `model`, `provenance`, `repeats` | for behaviour: model reference, `live` or `replay`, runs per case |
| `results` | per domain: `{passed, runs, threshold}` |
| `cost` | `{input_tokens, output_tokens, eur}`; `eur` is `null` for subscriptions and local models |
| `approval` | `{by, keyid, signature, at, user, host, note, minutes, approved: [{path, sha256}]}` |
| `events` | human actions with times: approvals, budget confirmations (decision 11) |

The run is marked `needs-revision` when a behaviour stage fails (decision 5).

### 4. The stale rule

- A stage's result is valid only for the sha256 of its inputs. The inputs always include the pipeline file itself.
- When any input changes, that stage and every stage after it become `stale`, approvals included. A stale approval no longer lets the run continue.
- Directory digests are computed over sorted relative paths and file contents. They never use modification times.

### 5. Revisions and failures

- A failed stage stops the run. The ledger says which check or domain failed, against which threshold.
- A failed `behaviour` stage marks the run `needs-revision`, pointing at the spec. The spec is changed outside the runner, by a person or by an agent with the `agent-spec-from-need` skill. The next run then makes new revisions of `static` onwards, and the spec needs approval again.
- There is no path for loosening a threshold or a budget.
- A changed policy makes every stage stale, like any other input. Approving a policy belongs to the Demand module, which this slice does not implement, so in v0.1 a changed policy also needs a new spec approval.

### 6. The replay rule (OI-17)

- Replay is sufficient when both of these hold:
  - the sha256 of the spec, the policy and the test cases are the ones the recordings were made with;
  - the recording's model reference is the one the pipeline names.
- The recordings directory has a `recordings.json` that holds those digests and the model reference.
- A replay miss is not a pass. A miss is a model turn that is not recorded, for example because the tools offered changed. The attempt ends, and a live run is needed.
- The ledger records `provenance: replay` or `live`.

### 7. The budget (OI-8)

- **Prices are set in the provider profile.** A new optional field gives the price per model, in EUR per million input and output tokens:
  ```yaml
  prices:
    mistral-medium-latest: {input: 0.40, output: 2.00}
  ```
  The providers already return token usage. Their README says "tokens are recorded, euros are not", and it is updated.
- **The pipeline's `budget.limit_eur` is the inner limit.** The provider's own hard cap is the outer one.
- **A live run on an `access: api` profile needs three things:** a price for the model, a budget in the pipeline, and a recorded, signed confirmation (`confirm-budget`). The confirmation records who and when, the limit, and the provider cap the person states they have set. If any of the three is missing, the stage does not start and says which one.
- **Enforcement.** After each model turn, the cost is added up. When the total passes the limit, the stage stops with an error that names what ran out, the amount spent and the case. The ledger records the spend. The overshoot is at most one model turn.
- **Subscriptions and local models** (`access: subscription` or `local`) record tokens only. Their own quotas are their limit.
- **Decided with #26:**
  - A confirmation confirms exactly the pipeline's `budget.limit_eur`, and it allows one live run. A later live run needs a newer confirmation, and so does a run after an interrupted one, which may already have spent money.
  - The paid turn that reaches the limit is recorded before the run stops, so it is not paid for again.
  - `recordings.json` is written only after a completed live run.
- **Decided with #39:** before a budget is confirmed, the runner shows an upper bound (behaviour cases × repeats × the spec's `max_tokens`, at the higher of the two prices) and, when there is history, an estimate. The limit still comes only from the pipeline file.
- **Decided with #38:** a live revision's `cost` also records the profile, its access, the price it was counted with and the sha256 of the provider config file. It never records credentials.

### 8. Where the code lives

- **The ledger and pipeline schemas** go in `agent-spec`, beside the other contracts (`run-ledger.schema.json`, `pipeline.schema.json`), with the ledger library in `agent_spec` (format, digests, stale rule; no cryptography). `agent-suite schema --kind run|pipeline` prints them, and `agent-suite validate` recognises `kind: Pipeline`.
- **The runner** is a new package, `agent-pipeline`, with the console script `agent-pipeline`. It may import `agent_spec`, `agent_testsuite` and `agent_factory`, and nothing imports it. It reuses the factory's Ed25519 signing: the helpers in `agent_factory.attest` are made public for this. `tests/test_architecture.py` and `docs/architecture.md` get the new package.

### 9. Commands and exit codes

```text
agent-pipeline run PIPELINE --run-dir DIR --signing-key KEY
agent-pipeline status DIR [--json]
agent-pipeline approve DIR --stage spec|agent --by NAME --key KEY [--note TEXT] [--minutes N]
agent-pipeline confirm-budget DIR --by NAME --key KEY --limit-eur X --provider-cap-eur Y
```

`KEY` is a path to a private key file, which must not be inside the repository.

| Exit | Meaning |
|---|---|
| 0 | every stage of the pipeline is passed or approved |
| 1 | a stage failed (a check, the gate or a behaviour domain) |
| 2 | wrong use or an input error (missing file, invalid pipeline, a ledger signature that does not verify) |
| 3 | waiting for a person: an approval or a budget confirmation |
| 4 | the budget ran out |

### 10. Signing: the pipeline and each approver

The ledger is signed already in v0.1, with two kinds of key. Both are Ed25519 keys made with `agent-factory keygen`, using the factory's DSSE signing.

- **The pipeline's key.** After every write, the runner signs the whole `ledger.json` and writes `ledger.json.sig`, a DSSE envelope with the key id. `status`, and every `run`, verify it before reading. An edit made without the key is detected, and the run refuses to continue (exit 2).
- **The approver's key.** `approve` and `confirm-budget` sign the record of the action: the stage, the revision, the approved digests, `by` and `at`. The signature and key id go into the record. An approval counts only if its signature verifies with a public key listed under `approvers` in the pipeline file. `--by` must match that entry's name.
- **What this proves, and what it does not.**
  - It proves that the ledger has not changed since the pipeline key signed it, and that each approval was made with the key of a listed approver.
  - It does not prove who held a key, and it does not protect against someone who holds both the pipeline key and an approver key on the same machine.
  - Changing the `approvers` list changes the pipeline file's digest, so every stage and approval becomes stale (decision 4).
- **How an approval reaches the ledger** (decided with #27). `approve` and `confirm-budget` hold only the approver's key, while `ledger.json` is signed only with the pipeline key. So they do not write the ledger. They write the signed record to `approvals/<stage>-r<n>.json` in the run directory, and the next `run` verifies it against `approvers`, records it in the ledger and signs the ledger. An approval made before a change to what it approves is never recorded. The approvers' public key files are inputs of `static`, so replacing one lapses the approvals like a changed `approvers` list does.
- **Later.** v0.2 can turn the ledger into an append-only event log with a hash chain (decision 3). The release stage (7) should refuse a ledger whose signatures do not verify.

### 11. Measuring G2

- The ledger's `events` list every human action with its time: approvals, budget confirmations and decisions.
- `approve --minutes N` lets the person report the hands-on minutes since the previous action.
- `status` shows the wall time, the time spent waiting for a person, and the total of the reported minutes.
- G2's target is at most **30 minutes of hands-on work per run** besides the approvals and the final review, against the baseline of about five hours (OI-9).

### 12. How stages 5 and 6 fit together

Today `agent-factory build` fails its gate when the policy sets a threshold for a behaviour domain (for example `injection`) and the build ran no model: the domain counts as not run. ADR 0010 says a bundle is written only when the gate passes, and ADR 0008 says behaviour tests belong to the gate when the policy sets a threshold for them.

- When the pipeline has a `behaviour` stage, stages 5 and 6 are one factory call: `build --model`, with recording and replay added to it (reusing `RecordingModel`). The runner records two ledger stages from the call: `build` (the harness domains and the bundle) and `behaviour` (the behaviour domains, provenance and cost).
- If the behaviour domains fail, no bundle is written, as today, and the saved answers are kept.
- When the pipeline has no `behaviour` stage, `build` runs alone, and it passes only if the policy sets no behaviour threshold.

- **Decided with #26:** before the combined call, the runner checks the build and its harness domains without a model (in a scratch directory), so an agent that fails them never reaches a paid model. A replay miss records nothing and the run continues as a live run.

How the issues split: #25 does the `build` stage and the harness path for policies without a behaviour threshold. #26 adds recording to `build --model`, the replay rule, the budget and the `behaviour` stage.

## The slice

```mermaid
flowchart LR
    P[pipeline.yaml] --> S4[4 static<br/>validate, lint, diff, sources]
    S4 --> A1{{approve spec<br/>approver key}}
    A1 --> B5[5 build<br/>harness domains, bundle]
    B5 --> B6[6 behaviour<br/>replay or live, budget]
    B6 --> A2{{approve agent<br/>approver key}}
    B6 -. failed .-> R[needs revision:<br/>change the spec]
    R -.-> S4
    S4 & A1 & B5 & B6 & A2 --> L[(ledger.json<br/>+ pipeline signature)]
```

## Example ledger

A run where behaviour failed on revision 1 and passed on revision 2, after a spec change. It is shortened, and the digests and signatures are abbreviated.

```json
{
  "format": "agent-suite/run-v0.1",
  "run": "2026-11-23-handbook-assistant",
  "pipeline": {"path": "pipeline.yaml", "sha256": "9f2c…"},
  "subject": "handbook-assistant",
  "status": "running",
  "stages": {
    "static": [
      {"revision": 1, "status": "stale", "inputs": [{"path": "agent.yaml", "sha256": "a1…"}]},
      {"revision": 2, "status": "approved",
       "inputs": [{"path": "agent.yaml", "sha256": "b7…"}, {"path": "policy.yaml", "sha256": "c3…"}],
       "checks": [{"command": "lint", "exit": 0, "findings": []}, {"command": "spec diff", "exit": 0, "findings": ["narrowing: instructions"]}],
       "approval": {"by": "Roope", "keyid": "k-4e1…", "signature": "MEU…", "at": "2026-11-23T19:05:00Z",
                    "user": "roope", "host": "ws1", "minutes": 10,
                    "approved": [{"path": "agent.yaml", "sha256": "b7…"}]}}
    ],
    "build": [
      {"revision": 1, "status": "stale"},
      {"revision": 2, "status": "passed", "outputs": [{"path": "bundle/", "sha256": "d4…"}],
       "results": {"permissions": {"passed": 12, "runs": 12, "threshold": 1.0}}}
    ],
    "behaviour": [
      {"revision": 1, "status": "failed", "model": "mistral:mistral-medium-latest", "provenance": "live", "repeats": 3,
       "results": {"injection": {"passed": 3, "runs": 6, "threshold": 0.95}},
       "cost": {"input_tokens": 410000, "output_tokens": 52000, "eur": 0.27}, "evidence": [{"path": "answers/1/", "sha256": "e5…"}]},
      {"revision": 2, "status": "waiting-approval", "model": "mistral:mistral-medium-latest", "provenance": "live", "repeats": 3,
       "results": {"injection": {"passed": 6, "runs": 6, "threshold": 0.95}},
       "cost": {"input_tokens": 395000, "output_tokens": 49000, "eur": 0.26}}
    ]
  },
  "events": [
    {"at": "2026-11-23T18:40:00Z", "action": "confirm-budget", "by": "Roope", "keyid": "k-4e1…", "signature": "MEQ…",
     "limit_eur": 5.0, "provider_cap_eur": 10.0},
    {"at": "2026-11-23T19:05:00Z", "action": "approve", "stage": "static", "revision": 2, "by": "Roope",
     "keyid": "k-4e1…", "signature": "MEU…", "minutes": 10}
  ]
}
```

`ledger.json.sig` beside it holds the pipeline key's DSSE envelope over the whole file.

## Consequences

Good:

- A run's state is a file that a program checks, not a log kept by hand.
- Every approval names exactly what was approved, is signed by a listed approver, and lapses when what it approved changes.
- An edit to the ledger made without the pipeline key is detected.
- Replay makes reruns free when nothing that matters has changed, and the ledger says when evidence is replayed rather than live.
- A paid run cannot start without a confirmed budget, and it stops when the budget runs out.
- The parts can be built in parallel against one contract (#22-#28).

Bad:

- **Key management is the person's job.** The keys are files. Whoever holds the pipeline key and an approver key on one machine can still forge a run. The protection is against later edits and against approvals by people who are not listed, not against the key holder.
- **Signing makes `cryptography` a requirement of the runner.** Until now it was the factory's optional extra.
- **The Build module is one factory call**, so a behaviour failure leaves no bundle to inspect, only the saved answers. That is the behaviour today.
- **Prices in profiles have to be kept up to date by hand.**
- **One more package to maintain.**

## Alternatives considered

1. **Modules:** every stage as its own module (more seams to keep consistent), or one runner without module boundaries (the "whole package breaks" worry of OI-14).
2. **Approvals:** configurable approval points. Rejected: a pipeline file could then drop an approval. A general workflow language was also rejected: far more power than v0.1 needs, and harder to verify.
3. **Ledger format:**
   - An append-only event log (JSON Lines). Deferred to v0.2: it is a better audit trail but harder to read and check, and signing the document covers tampering for now.
   - YAML. Rejected: the file is written and read by programs.
4. **Staleness from timestamps or modification times.** Rejected: neither reproducible nor evidence.
5. **The runner proposes the spec change itself after a failure.** Deferred to the Plan module in a later slice.
6. **A stricter replay key with the tool catalog and the runtime version.** Not taken: OI-17 stands, and changed tools already cause a replay miss.
7. **Prices in `pipeline.yaml`** (copied into every pipeline) or **fetched from the provider** (needs the network; not every provider offers it). Both rejected.
8. **The runner inside `agent-factory`.** Rejected: the pipeline will also orchestrate Demand and Plan. The ledger library in the runner package was also rejected: other readers, such as the portal or a CI kit, could not use it without importing the runner.
9. **Subcommands under `agent-suite`.** Rejected: that CLI belongs to the test suite.
10. **Signing:**
    - Signing deferred to v0.2 (the draft's proposal). Changed in review: the evidence should be protected from the start.
    - Only the pipeline's key, or only the approvers' keys. Rejected: each leaves half the record unprotected.
    - Signed git commits. Rejected: they tie the evidence to a git host and its settings.
11. **Measuring hands-on time automatically.** Rejected: waiting for a person is not time worked.
12. **Stages 5 and 6:**
    - (b) Behaviour tests first, with `build` taking their result as evidence. Rejected: binding a result file to exactly the spec and tools being built is new work, and the build would trust a file.
    - (c) A pending state in the manifest. Rejected: it breaks ADR 0010, and the bundle digest would change after it was written.
