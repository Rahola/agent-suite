# ADR 0015: The pipeline and the run ledger, v0.1

Status: **proposed** (draft for review, 22 Nov 2026). Each decision gives a proposal and its alternatives. The maintainer confirms or changes them in review. After that, the rejected alternatives move to "Alternatives considered" and the status becomes `accepted`.

## Context

The process has been run end to end once ([end-to-end report](../demo/end-to-end.md)): governance documents → policy → spec from a need → build gate → behaviour tests. It worked, and the gate stopped an agent that should not be released. But it took about five hours of active work at the machine, the run's state lived in a hand-kept `run-log.md`, and every step was started by hand.

The [productisation plan](../design/productisation/README.md) chose proposal B, a declared pipeline with a run ledger, as the first thing to build ([OI-19](../design/productisation/demand-open-items.md)). Its first slice is stages 4-6: static checks, build and gate, and behaviour tests. The purpose, in the maintainer's words: go from a need to a product decisively, efficiently and in a controlled way, with security, governance and risk management accounted for. The evidence that this was done is the valuable part.

This ADR is the contract that issues #22-#28 build against. It builds on these decided open items: OI-8 (budget), OI-14 (modules), OI-17 (replay), OI-19 (B first) and OI-20 (OCI image and shims).

## Decision

### 1. Modules and stages

**Proposal.** Four modules, each ending in a person's approval:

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

**Alternatives.**
- Every stage is its own module: more seams, but more to keep consistent.
- One runner with no module boundaries: simpler, but this is exactly the "whole package breaks" worry of OI-14.

### 2. `pipeline.yaml` (`kind: Pipeline`)

**Proposal.** The file declares what to run on, and with which model and budget. It does not declare whether there are approvals: in v0.1 the two approval points are fixed by the format. The spec is approved after `static`, and the agent is approved after `behaviour`. No setting removes them.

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
stages:
  - static
  - build
  - behaviour:
      model: mistral:mistral-medium-latest
      repeats: 3
      recordings: recordings/          # replay rule, decision 6
      budget:
        limit_eur: 5.00                # inner limit, decision 7
```

- Paths are relative to the pipeline file.
- Credentials never appear in the file: profiles name environment variables, as today.
- Thresholds are not in the file. They come only from the policy, and the schema has no field that could override them.

**Alternatives.**
- Configurable approval points: more flexible, but a file could then drop an approval, which this suite exists to prevent.
- A general workflow language (arbitrary steps and conditions): far more power than v0.1 needs, and much harder to verify.

### 3. The run ledger (`format: agent-suite/run-v0.1`)

**Proposal.** One JSON document per run, `ledger.json`, in the run directory. It is written only by the runner, through the ledger library.

- The top level holds the run id, the pipeline file and its digest, the subject's name, and the stages.
- Each stage holds a list of revisions.
- A revision is immutable once it is finished. A new revision is added, never overwritten.

Fields of a revision:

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
| `approval` | `{by, at, user, host, note, minutes, approved: [{path, sha256}]}` |
| `events` | human actions with times: approvals, budget confirmations (decision 11) |

**Alternatives.**
- An append-only event log (JSON Lines) from which the state is derived. It is better as an audit trail, and it can be hash-chained (decision 10). It is also harder to read and to check. Proposed for v0.2, together with signing.
- YAML, as in the plan's sketch: easier to read by hand, but this file is written by a program and read by programs and the status command.

### 4. The stale rule

**Proposal.**
- A stage's result is valid only for the sha256 of its inputs. The inputs always include the pipeline file itself.
- When any input changes, that stage and every stage after it become `stale`, approvals included. A stale approval no longer lets the run continue.
- Directory digests are computed over sorted relative paths and file contents. They never use modification times.

**Alternatives.** Timestamps or file modification times: rejected, because they are neither reproducible nor evidence.

### 5. Revisions and failures

**Proposal.**
- A failed stage stops the run. The ledger says which check or domain failed, against which threshold.
- A failed `behaviour` stage marks the run `needs-revision`, pointing at the spec. The spec is changed outside the runner (by a person, or by an agent with the `agent-spec-from-need` skill). The next run then makes new revisions of `static` onwards, and the spec needs approval again.
- There is no path for loosening a threshold or a budget. A changed policy makes every stage stale, like any other input. Approving a policy belongs to the Demand module, which this slice does not implement, so in v0.1 a changed policy also needs a new spec approval.

**Alternatives.** The runner proposes the spec change itself, with the skill. This belongs to the Plan module and a later slice. For now the gap stays visible.

### 6. The replay rule (OI-17, decided)

**Proposal.**
- Replay is sufficient when both of these hold:
  - the sha256 of the spec, the policy and the test cases are the ones the recordings were made with;
  - the recording's model reference is the one the pipeline names.
- The recordings directory has a `recordings.json` that holds those digests and the model reference.
- A replay miss is not a pass. A miss is a model turn that is not recorded, for example because the tools offered changed. The attempt ends, and a live run is needed.
- The ledger records `provenance: replay` or `live`.

**Alternative.** Also add the tool catalog and the runtime version to the key. This is stricter. A changed tool list already causes a miss, because the recorded request includes the tools, but a changed runtime that sends the same request does not. This would extend OI-17, so the maintainer decides.

### 7. The budget (OI-8, decided)

**Proposal.**
- **Prices are set in the provider profile.** A new optional field gives the price per model, in EUR per million input and output tokens:
  ```yaml
  prices:
    mistral-medium-latest: {input: 0.40, output: 2.00}
  ```
  The providers already return token usage. Today their README says "tokens are recorded, euros are not", so this is new.
- **The pipeline's `budget.limit_eur` is the inner limit.** The provider's own hard cap is the outer one.
- **A live run on an `access: api` profile needs three things:** a price for the model, a budget in the pipeline, and a recorded confirmation (`confirm-budget`). The confirmation records who and when, the limit, and the provider cap the person states they have set. If any of the three is missing, the stage does not start and says which one.
- **Enforcement.** After each model turn, the cost is added up. When the total passes the limit, the stage stops with an error that names what ran out, the amount spent and the case. The ledger records the spend. The overshoot is at most one model turn.
- **Subscriptions and local models** (`access: subscription` or `local`) record tokens only. Their own quotas are their limit.

**Alternatives.**
- Prices in `pipeline.yaml`: simpler, but prices belong to the model and would be copied into every pipeline.
- Fetching prices from the provider: needs the network, and not every provider offers it.

### 8. Where the code lives

**Proposal.**
- **The ledger and pipeline schemas** go in `agent-spec`, beside the other contracts (`run-ledger.schema.json`, `pipeline.schema.json`), with the ledger library in `agent_spec`. `agent-suite schema --kind run|pipeline` prints them, and `agent-suite validate` recognises `kind: Pipeline`.
- **The runner** is a new package, `agent-pipeline`, with the console script `agent-pipeline`. It may import `agent_spec`, `agent_testsuite` and `agent_factory`, and nothing imports it. `tests/test_architecture.py` and `docs/architecture.md` get the new package.

**Alternatives.**
- The runner inside `agent-factory`: one package fewer. But the factory is the Build and Run modules, and the pipeline will also orchestrate Demand and Plan (skills).
- The ledger library in the runner package: then other packages, such as the portal or a later CI kit, could not read the ledger without importing the runner.

### 9. Commands and exit codes

**Proposal.**

```text
agent-pipeline run PIPELINE --run-dir DIR
agent-pipeline status DIR [--json]
agent-pipeline approve DIR --stage spec|agent --by NAME [--note TEXT] [--minutes N]
agent-pipeline confirm-budget DIR --by NAME --limit-eur X --provider-cap-eur Y
```

| Exit | Meaning |
|---|---|
| 0 | every stage of the pipeline is passed or approved |
| 1 | a stage failed (a check, the gate or a behaviour domain) |
| 2 | wrong use or an input error (missing file, invalid pipeline) |
| 3 | waiting for a person: an approval or a budget confirmation |
| 4 | the budget ran out |

**Alternatives.** Subcommands under `agent-suite`. Rejected: that CLI belongs to the test suite, and the package boundaries would blur.

### 10. Approver identity and tampering

**Proposal.**
- `--by` is required. The runner also records the local user and host name.
- The documentation states plainly that in v0.1 this is a record, not proof: anyone with access to the run directory can edit `ledger.json`.
- Signing is deferred to v0.2. It would come with the event log of decision 3, as a hash chain signed with the Ed25519 keys the factory already has (`agent-factory keygen`). The release stage (7), which is not in this slice, should then refuse an unsigned ledger.

**Alternatives.**
- Sign the ledger already in v0.1 with the factory's key. Stronger evidence from the start, but more work in the first slice.
- Keep the ledger in git and rely on signed commits. This ties the evidence to a git host and its settings.

### 11. Measuring G2

**Proposal.**
- The ledger's `events` list every human action with its time: approvals, budget confirmations and decisions.
- `approve --minutes N` lets the person report the hands-on minutes since the previous action.
- `status` shows the wall time, the time spent waiting for a person, and the total of the reported minutes.
- G2 is measured from these, against the baseline of about five hours (OI-9).

**Alternatives.** Measuring hands-on time automatically. This is not possible honestly: time waiting for a person is not time worked.

### 12. How stages 5 and 6 fit together

Today `agent-factory build` fails its gate when the policy sets a threshold for a behaviour domain (for example `injection`) and the build ran no model: the domain counts as not run. ADR 0010 says a bundle is written only when the gate passes, and ADR 0008 says behaviour tests belong to the gate when the policy sets a threshold for them.

**Proposal: (a).**
- When the pipeline has a `behaviour` stage, stages 5 and 6 are one factory call: `build --model`, with recording and replay added to it (reusing `RecordingModel`). The runner records two ledger stages from the call: `build` (the harness domains and the bundle) and `behaviour` (the behaviour domains, provenance and cost).
- If the behaviour domains fail, no bundle is written, as today, and the saved answers are kept.
- When the pipeline has no `behaviour` stage, `build` runs alone, and it passes only if the policy sets no behaviour threshold.

**Alternatives.**
- **(b)** Stage 6 runs the behaviour domains first, with `agent-suite test --model`, and `build` takes their recorded result as evidence. This keeps the stages apart, but the build would trust a result file, and binding that result to exactly the spec and tools being built is new work.
- **(c)** `build` writes the behaviour domains as pending, and a later step completes the manifest. Rejected: it breaks ADR 0010 (a bundle only after a passed gate), and the bundle digest would change after it was written.

How the issues split under (a): #25 does the `build` stage, and the harness path for policies without a behaviour threshold. #26 adds recording to `build --model`, the replay rule, the budget and the `behaviour` stage.

## The slice

```mermaid
flowchart LR
    P[pipeline.yaml] --> S4[4 static<br/>validate, lint, diff, sources]
    S4 --> A1{{approve spec}}
    A1 --> B5[5 build<br/>harness domains, bundle]
    B5 --> B6[6 behaviour<br/>replay or live, budget]
    B6 --> A2{{approve agent}}
    B6 -. failed .-> R[needs revision:<br/>change the spec]
    R -.-> S4
    S4 & A1 & B5 & B6 & A2 --> L[(ledger.json)]
```

## Example ledger

A run where behaviour failed on revision 1 and passed on revision 2, after a spec change (shortened; digests abbreviated):

```json
{
  "format": "agent-suite/run-v0.1",
  "run": "2026-11-23-handbook-assistant",
  "pipeline": {"path": "pipeline.yaml", "sha256": "9f2c…"},
  "subject": "handbook-assistant",
  "stages": {
    "static": [
      {"revision": 1, "status": "stale", "inputs": [{"path": "agent.yaml", "sha256": "a1…"}]},
      {"revision": 2, "status": "approved",
       "inputs": [{"path": "agent.yaml", "sha256": "b7…"}, {"path": "policy.yaml", "sha256": "c3…"}],
       "checks": [{"command": "lint", "exit": 0, "findings": []}, {"command": "spec diff", "exit": 0, "findings": ["narrowing: instructions"]}],
       "approval": {"by": "Roope", "at": "2026-11-23T19:05:00Z", "user": "roope", "host": "ws1", "minutes": 10,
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
    {"at": "2026-11-23T18:40:00Z", "action": "confirm-budget", "by": "Roope", "limit_eur": 5.0, "provider_cap_eur": 10.0},
    {"at": "2026-11-23T19:05:00Z", "action": "approve", "stage": "static", "revision": 2, "by": "Roope"}
  ]
}
```

## Consequences

Good:

- A run's state is a file that a program checks, not a log kept by hand.
- Every approval names exactly what was approved, and it lapses when that changes.
- Replay makes reruns free when nothing that matters has changed, and the ledger says when evidence is replayed rather than live.
- A paid run cannot start without a confirmed budget, and it stops when the budget runs out.
- The parts can be built in parallel against one contract (#22-#28).

Bad:

- v0.1 identity and the ledger itself are not tamper-proof (decision 10).
- With (a), the Build module is one factory call, so a behaviour failure leaves no bundle to inspect, only the saved answers. That is the behaviour today.
- Prices in profiles have to be kept up to date by hand.
- One more package to maintain.

## Alternatives considered

Listed per decision above, until review. After review, the rejected ones are moved here.
