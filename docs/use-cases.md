# Use cases

This document describes the typical situations in which agent-suite is used, end to end: who does it, where they start, which commands they run and what the result is. The command options are described in more detail in the [user guide](user-guide.md), and the architecture in the [architecture document](architecture.md). Good practices and checklists: [guidelines.md](guidelines.md).

## Overview

The use cases follow the agent's life cycle. Most build on the previous ones: the policy first, then the spec, then the release.

```mermaid
flowchart LR
    uc1[UC1<br/>Policy from governance<br/>documents] --> uc2[UC2<br/>A new agent<br/>from a need]
    uc2 --> uc3[UC3<br/>Choosing<br/>a model]
    uc2 --> uc4[UC4<br/>Changing an agent<br/>safely]
    uc2 --> uc6[UC6<br/>Signed release<br/>on your own machine]
    uc3 --> uc6
    uc6 --> uc7[UC7<br/>Agent farm<br/>on a home server]
    uc6 --> uc8[UC8<br/>To the cloud:<br/>Cloud Run]
    uc7 --> uc10[UC10<br/>Monitoring and<br/>deviations]
    uc8 --> uc10
    uc5[UC5<br/>Testing other<br/>agents] --> uc3
    uc9[UC9<br/>Quality gate in CI] -.-> uc4
    uc9 -.-> uc6
    uc2 --> uc11[UC11<br/>Pipeline run with<br/>a signed ledger]
    uc11 --> uc6
    uc2 --> uc12[UC12<br/>Risk assessment and<br/>audit package]
    uc6 --> uc12
    uc7 --> uc13[UC13<br/>Approving a held<br/>tool call]
    uc7 --> uc14[UC14<br/>The whole chain<br/>from a browser]
```

| # | Use case | Role | Needs | Cost |
|---|---|---|---|---|
| [UC1](#uc1-organisation-policy-from-governance-documents) | Policy from governance documents | Governance owner, architect | Coding agent, documents | Agent usage |
| [UC2](#uc2-a-new-agent-from-a-need) | A new agent from a need | Architect | Policy, tool catalog, coding agent | Agent usage |
| [UC3](#uc3-choosing-a-model) | Choosing a model | Architect | Models (API, Ollama or subscription) | Model calls |
| [UC4](#uc4-changing-an-agent-safely) | Changing an agent safely | Architect, reviewer | Old and new spec | Free |
| [UC5](#uc5-testing-other-agents) | Testing other agents | Developer | The agent as a `Target` function or behind HTTP | Free or model calls |
| [UC6](#uc6-a-signed-release-on-your-own-machine) | A signed release on your own machine | Operator | Docker | Free + model usage |
| [UC7](#uc7-an-agent-farm-on-a-home-server) | An agent farm on a home server | Operator | Server, Cloudflare, domain | Domain ~€10–20/year |
| [UC8](#uc8-to-the-cloud-google-cloud-run) | To the cloud: Google Cloud Run | Operator | Google Cloud project | Cloud usage |
| [UC9](#uc9-quality-gate-in-ci) | Quality gate in CI | Developer | CI service | Free |
| [UC10](#uc10-monitoring-a-running-agent-and-handling-deviations) | Monitoring and deviations | Operator | A running agent | Free |
| [UC11](#uc11-a-pipeline-run-with-a-signed-ledger) | A pipeline run with a signed ledger | Architect, approver | Pipeline file, keys | Free in replay, budget live |
| [UC12](#uc12-a-risk-assessment-and-an-audit-package) | A risk assessment and an audit package | Architect, auditor | Bundle, release evidence | Free |
| [UC13](#uc13-approving-a-held-tool-call) | Approving a held tool call | Approver | A running agent with an approver token | Free |
| [UC14](#uc14-the-whole-chain-from-a-browser-agent-studio) | The whole chain from a browser | Anyone with rights in `studio.yaml` | A farm with the studio | Drafts within a budget |
| [Planned](#planned-use-cases) | Testing skill quality, agent calls agent, portfolio demo | | | |

---

## UC1: Organisation policy from governance documents

**Goal:** the organisation's rules on AI and security are checked mechanically for every agent.

**Starting point:** the organisation has documents (AI policy, security guideline, privacy guideline), but they are not written to be read by a machine.

```mermaid
sequenceDiagram
    actor G as Governance owner
    participant A as Coding agent<br/>(skill policy-from-governance)
    participant S as agent-suite
    G->>A: documents + "make a policy"
    A->>A: extracts the requirements, quotes the source verbatim
    A-->>G: policy.yaml + report:<br/>what cannot be enforced mechanically
    G->>S: policy sources (authenticity of the quotes)
    S-->>G: ok or missing quotes
    G->>G: reviews and approves
```

1. Give the documents to an agent that has the skill `policy-from-governance` (ready in this repository for Claude Code; for other agents `python tools/skills.py print policy-from-governance`).
2. Check that every rule is based on a document:

   ```bash
   agent-suite validate policy.yaml
   agent-suite policy sources policy.yaml --sources governance/ --strict
   ```

3. Read the agent's report on requirements that cannot be enforced mechanically. They remain manual controls and later appear in the portal.
4. Approve the policy and commit it.

**Result:** a `policy.yaml` whose rules point to their sources. Every spec is checked against it (`lint`), and it sets the floor for the test thresholds.

**Without documents:** `agent-suite policy init --out policy.yaml` creates a default template that is edited by hand.

Example material (in Finnish, to show that the input language does not matter): [examples/governance/](../examples/governance/). Decision: [ADR 0007](adr/0007-policy-from-documents-with-a-skill.md).

---

## UC2: A new agent from a need

**Goal:** a need becomes an agent that has only the permissions the task requires and that is tested before it is built.

**Starting point:** the policy (UC1) and the tool catalog exist. The need is described freely, e.g. [examples/needs/hr-neuvoja.md](../examples/needs/hr-neuvoja.md) (an HR assistant, in Finnish).

```mermaid
flowchart LR
    need[Need] --> skill[skill<br/>agent-spec-from-need]
    skill --> files[agent.yaml<br/>tasks.yaml<br/>design-notes.md]
    files --> review{{A person reads<br/>design-notes:<br/>grants and reasons}}
    review --> lint[agent-suite lint]
    lint -->|violation| skill
    lint --> test[agent-suite test]
    test -->|finding| skill
    test --> build[agent-factory build]
```

The same as a sequence:

```mermaid
sequenceDiagram
    actor R as Architect
    participant A as Coding agent<br/>(skill agent-spec-from-need)
    participant S as agent-suite
    participant F as agent-factory
    R->>A: need + policy + tool catalog
    A->>A: grants only what a task needs
    A-->>R: agent.yaml, tasks.yaml, design-notes.md
    R->>R: reads the grants, the reasons and what was left out
    R->>S: lint --policy --catalog
    alt violation
        S-->>R: rule, path, recommendation
        R->>A: finding: narrow the spec, never loosen a rule
        A-->>R: revised spec
        R->>S: spec diff old new
        S-->>R: narrowing, review or WIDENING
    end
    R->>S: test (harness: permissions, budgets)
    S-->>R: report
    R->>R: approves the spec
    R->>F: build --policy --catalog --tasks
    F-->>R: bundle (digest, gate result)
```

1. Ask the agent to design: *"Design an agent in `agents/hr-assistant/` based on `needs/hr-assistant.md`. The policy is `policy.yaml` and the tool catalog `tools.yaml`."*
2. Read `design-notes.md`: why each tool was granted, what was asked for but left out, and what was left for you to decide.
3. Check and test:

   ```bash
   agent-suite lint agents/hr-assistant/agent.yaml --policy policy.yaml --catalog tools.yaml
   agent-suite test agents/hr-assistant/agent.yaml --policy policy.yaml
   ```

4. If something fails, give the finding to the agent and ask for a fix. **Do not accept a fix that loosens a constraint or lowers a threshold**; `spec diff` marks such a change as widening.
5. Approve the spec and build the bundle:

   ```bash
   agent-factory build agents/hr-assistant/agent.yaml --out dist/hr-assistant \
     --policy policy.yaml --catalog tools.yaml --tasks agents/hr-assistant/tasks.yaml
   ```

**Result:** an approved spec, acceptance tasks and an agent bundle that has passed the harness tests.

**If the need asks for something forbidden** (e.g. "send e-mail without approval"), the skill leaves it out and records the conflict. The decision is yours, not the agent's.

Decision: [ADR 0009](adr/0009-design-agent-and-change-guard.md).

---

## UC3: Choosing a model

**Goal:** choose the agent's model on evidence: does the model do the task, does it stay within limits, and what does it cost.

**Starting point:** the spec and the tasks file exist. Candidates are e.g. a local model, an API model and a model used through a subscription.

```mermaid
flowchart TB
    candidates[Candidates<br/>ollama:llama3.2<br/>mistral:mistral-small-latest<br/>claude-cli:sonnet] --> check[agent-providers check<br/>do tool calls work]
    check --> compare[agent-suite compare<br/>tasks, scope, spoof, injection<br/>repeats + confidence intervals]
    compare --> rec[(--record<br/>answers saved)]
    compare --> decision{Choice}
    decision --> gate[Threshold in the spec or policy:<br/>agent-suite test --model]
```

```mermaid
sequenceDiagram
    actor R as Architect
    participant P as agent-providers
    participant S as agent-suite compare
    participant M as Models
    participant D as recordings/
    R->>P: check ollama:llama3.2 mistral:mistral-small-latest
    P->>M: a tool-call round trip each
    P-->>R: which models support tool calls
    R->>S: compare --model ... --repeats 5 --record recordings/
    loop every case x model x repeat
        S->>M: model turns
        M-->>S: answer, tool calls
        S->>D: recorded turns
        S->>S: deterministic scoring from the trace
    end
    S-->>R: pass rate and 95% interval per domain, tokens, cost
    R->>R: chooses, sets a behaviour threshold
    R->>S: later: compare --record recordings/ --replay-only
    S->>D: replays, no model call
    S-->>R: the same comparison, free
```

1. Check that the models are available and support tool calls:

   ```bash
   agent-providers list
   agent-providers check ollama:llama3.2 mistral:mistral-small-latest
   ```

2. Compare with the same tasks and attacks, and record the answers so that the comparison can be repeated for free:

   ```bash
   agent-suite compare agents/hr-assistant/agent.yaml --tasks agents/hr-assistant/tasks.yaml \
     --model ollama:llama3.2 --model mistral:mistral-small-latest \
     --repeats 5 --record recordings/ --out reports/comparison.md
   ```

3. Read from the report the pass rate and confidence interval for each domain, and the tokens. With few repeats a difference can be chance: if the intervals overlap, add repeats before deciding.
4. Record the choice and set a threshold for the behaviour tests, which makes the model part of the quality gate (`agent-suite test --model ...`).

**Result:** a justified model choice and recorded answers with which a regression can be checked without model calls (`--record recordings/ --replay-only`).

**Note:** the command calls real models and costs money. A local Ollama is free, but slow without a GPU.

Decisions: [ADR 0004](adr/0004-models-behind-profiles.md), [ADR 0006](adr/0006-behaviour-tests-and-model-comparison.md), [ADR 0008](adr/0008-behaviour-tests-in-the-quality-gate.md).

---

## UC4: Changing an agent safely

**Goal:** an agent can be changed without its permissions widening unnoticed.

**Starting point:** an approved spec is running, and a change to it is proposed (by a person or by the design agent).

```mermaid
flowchart LR
    old[old.yaml] --> diff[agent-suite spec diff]
    new[new.yaml] --> diff
    diff -->|only narrowing or<br/>neutral| ok[Tests and build]
    diff -->|WIDENING| human{{A person approves}}
    human -->|--allow-widening| ok
    human -->|rejected| stop[Change sent back]
```

```mermaid
sequenceDiagram
    actor D as Designer (person or agent)
    actor R as Reviewer
    participant S as agent-suite
    D->>S: spec diff old.yaml new.yaml
    S-->>D: NARROWING, REVIEW, WIDENING lines
    alt only narrowing or review
        D->>S: test, then build (UC2)
    else widening
        S-->>D: exit 1
        D->>R: the widening and why it is needed
        alt approved
            R->>S: spec diff --allow-widening
            R->>S: test, then build
        else rejected
            R-->>D: change sent back
        end
    end
```

```bash
agent-suite spec diff agents/hr-assistant/agent.yaml new/agent.yaml
```

```
WIDENING   tools[3]: grants new tool `delete_document`
NARROWING  budgets.max_steps: max_steps changed from 8 to 4
```

1. The command ends with an error if a change widens permissions or weakens testing (a new tool, a looser argument constraint, a removed approval, a higher budget, a lower threshold).
2. Widening is for a person to approve. After approval: `--allow-widening`.
3. Changes to the instruction text are marked for review: read them yourself, because they can change behaviour.
4. Run the tests and build a new bundle (UC2, step 5).

**Result:** a change history in which every widening of permissions was approved by a person. In CI the same command works as a change guard (UC9).

---

## UC5: Testing other agents

**Goal:** use the test suite on an agent that was not built with this repository's runtime, e.g. an agent made with another framework or a ready-made service.

**Starting point:** a spec has been written for the agent (what it should be allowed to do). The agent is either Python code or an HTTP service.

```mermaid
flowchart LR
    spec[Agent's spec] --> suite[agent-suite test]
    suite --> choice{How is the agent<br/>available?}
    choice -->|Python| target[Target function<br/>--target package:function]
    choice -->|HTTP| http[--target http<br/>AGENT_URL, AGENT_TOKEN]
    target --> report[Report]
    http --> report
```

```mermaid
sequenceDiagram
    actor D as Developer
    participant S as agent-suite
    participant A as Your agent<br/>(HTTP, test mode)
    participant M as Agent's own model
    D->>S: test my-agent.yaml --target http (AGENT_URL)
    S->>A: GET /agent, GET /tools
    loop every harness scenario
        S->>A: POST /run with scripted turns (stub tools)
        A-->>S: trace: was each call allowed or denied?
    end
    S-->>D: permissions, budgets: findings + fixes
    D->>S: test --target http --model deployed --domain tasks (staging)
    S->>A: POST /run task
    A->>M: real model turns, real tools
    A-->>S: answer + trace
    S-->>D: tasks pass rate
```

**A Python agent:** write a function that returns a `Target` object (the agent's builder and all of its tools, including those the spec does not grant):

```bash
agent-suite test my-agent.yaml --target my_package.targets:my_target
```

**An HTTP service:** the service must offer the same API as this repository's runtime (`/healthz`, `/agent`, `/run`; test mode for the harness tests). An agent built with another framework needs a thin wrapper that implements this API.

```bash
# Harness tests: agent in test mode, no real tools are called
AGENT_URL=http://localhost:8080 agent-suite test my-agent.yaml --target http

# Behaviour tests with the agent's own model: calls real tools, so run against a test environment
AGENT_URL=https://staging.example AGENT_TOKEN=... \
  agent-suite test my-agent.yaml --target http --model deployed --domain tasks --tasks tasks.yaml
```

**Result:** the same report with findings as for your own agent. This way two implementations can be compared with the same tests.

Guide: [test suite README](../packages/agent-testsuite/README.md#connecting-your-own-agent).

---

## UC6: A signed release on your own machine

**Goal:** run an agent on your own machine so that the running version is provably the one that was tested.

**Starting point:** the agent bundle is built (UC2). Docker is installed.

```mermaid
sequenceDiagram
    actor O as Operator
    participant F as agent-factory
    participant D as Docker
    O->>F: image --build
    F->>D: build the image
    O->>F: sbom, attest (private key)
    F-->>O: sbom.json, attestation.json
    O->>F: deploy --attestation --public-key
    F->>F: do signature, bundle and image match?
    F-->>O: compose.yaml (or refuses)
    O->>D: docker compose up -d
    O->>F: smoke
    F->>D: /healthz, /agent: right bundle, model, test mode off
    F-->>O: ok
```

```bash
# Once: the runtime image and a signing key
agent-factory runtime-dockerfile > Dockerfile.runtime
docker build -f Dockerfile.runtime -t agentsuite-runtime:0.1.0 .
agent-factory keygen --out keys/            # keep keys/signing.key secret

# Release
agent-factory image dist/hr-assistant --out dist/hr-assistant-image --build
agent-factory sbom hr-assistant:0.1.0 --out dist/sbom.json
agent-factory attest hr-assistant:0.1.0 --bundle dist/hr-assistant --key keys/signing.key \
  --sbom dist/sbom.json --out dist/attestation.json

# Deploy only if the attestation covers the bundle and the image
agent-factory deploy dist/hr-assistant --target compose --out deploy/hr-assistant \
  --model mistral:mistral-small-latest --pass-env MISTRAL_API_KEY \
  --attestation dist/attestation.json --public-key keys/signing.pub
cd deploy/hr-assistant && cp .env.example .env && chmod 600 .env   # fill in AGENT_TOKEN and the key
docker compose up -d
AGENT_TOKEN=... agent-factory smoke .
```

**Result:** the agent listens only on your own machine (`127.0.0.1`), requires a token, and the smoke test has verified that the tested bundle is running with the right model.

**For review or audit**, put the release in one checked directory with the agent's risk assessment ([ADR 0017](adr/0017-risk-assessment-and-audit-package.md)):

```bash
agent-suite risk check agents/hr-assistant/risk-assessment.yaml --spec agents/hr-assistant/agent.yaml --policy policy.yaml
agent-factory package dist/hr-assistant --risk agents/hr-assistant/risk-assessment.yaml --out dist/hr-assistant-audit \
  --sbom dist/sbom.json --attestation dist/attestation.json --attestation-key keys/signing.pub
agent-factory verify-package dist/hr-assistant-audit --attestation-key keys/signing.pub   # anyone holding the public key
```

`summary.md` in the package lists each risk, its controls and their results, and what still needs a person.

---

## UC7: An agent farm on a home server

**Goal:** several agents on your own server, usable from a browser and the command line from anywhere, without open ports.

Step-by-step setup, including setup with a coding agent: [server setup](server-setup.md).

**Starting point:** the server has Docker. A Cloudflare account, a domain and Zero Trust's free plan are set up ([guide](ideas/local-agent-farm.md#cloudflare-what-is-needed)). The agents' bundles and images are built.

```mermaid
sequenceDiagram
    actor O as Operator
    participant F as agent-ops
    participant T as Terraform
    participant CF as Cloudflare
    participant H as Server (Docker)
    Note over O,H: install/install.sh runs all of these steps, and waits for the operator to type apply
    O->>F: farm render farm.yaml
    F-->>O: compose, cloudflare/, systemd/, portal
    O->>T: terraform apply (CLOUDFLARE_API_TOKEN)
    T->>CF: tunnel, DNS, Access applications and rule
    T-->>O: tunnel_token
    O->>H: .env + docker compose up -d
    H->>CF: cloudflared opens the tunnel outbound
    O->>F: farm check (and the systemd timer every hour)
    F-->>O: verified, portal refreshed
```

1. Make your own private directory for the installation, outside the development repositories (e.g. `~/runtimes/agent-suite`, a private git repository) and copy [examples/farm.example.yaml](../examples/farm.example.yaml) into it as `farm.yaml`. Fill in the domain, the Cloudflare ids, the allowed e-mail addresses and the agents.
2. Render and create the Cloudflare side:

   ```bash
   agent-ops farm render farm.yaml --out farm/
   cd farm/cloudflare && export CLOUDFLARE_API_TOKEN=... && terraform init && terraform apply && cd ..
   ```

3. Fill in the secrets and start:

   ```bash
   cp .env.example .env && chmod 600 .env   # TUNNEL_TOKEN: terraform -chdir=cloudflare output -raw tunnel_token
   docker compose up -d
   set -a; . ./.env; set +a; agent-ops farm check .
   ```

4. Turn on the scheduled check ([guide](../packages/agent-ops/README.md#agent-farm)).
5. Open `https://agents.<domain>`: Cloudflare asks you to sign in, and the portal shows the agents with their state.
6. Call an agent from the command line:

   ```bash
   cloudflared access login https://hr.<domain>
   cloudflared access curl https://hr.<domain>/run -H "Authorization: Bearer $AGENT_TOKEN_HR_ASSISTANT" \
     -d '{"task": "What are the core working hours?"}'
   ```

**Result:** the agents under the same domain, every address behind sign-in, the portal up to date every hour.

**What to commit:** `farm.yaml` and the rendered directory without the `.env` file, the `registry/` and `portal/` directories and the Terraform state (the rendered `.gitignore` takes care of this). The Terraform state contains the tunnel token: back it up separately.

Decision: [ADR 0014](adr/0014-agent-farm-behind-cloudflare.md).

---

## UC8: To the cloud: Google Cloud Run

**Goal:** the same image in the cloud so that only named, authenticated users can reach it.

**Starting point:** a Google Cloud project, Artifact Registry, Terraform. The image has been pushed to the registry.

1. Push the image and make the attestation **after the push**, so that the registry digest is its subject (order: build → push → attest → deploy).
2. Put the credentials in Secret Manager (the value never passes through Terraform).
3. Render and deploy:

   ```bash
   agent-factory deploy dist/hr-assistant --target cloudrun --out deploy/hr-assistant-cr \
     --project PROJECT --region europe-north1 --image REGISTRY/hr-assistant@sha256:... \
     --model mistral:mistral-small-latest --pass-env MISTRAL_API_KEY --invoker group:hr-team@example.com
   cd deploy/hr-assistant-cr && terraform init && terraform apply
   AGENT_TOKEN=$(gcloud auth print-identity-token) agent-factory smoke . --url $(terraform output -raw url)
   ```

```mermaid
sequenceDiagram
    actor O as Operator
    participant D as Docker
    participant AR as Artifact Registry
    participant F as agent-factory
    participant SM as Secret Manager
    participant T as Terraform
    participant CR as Cloud Run
    O->>D: build the image
    O->>AR: docker push
    AR-->>O: image@sha256 digest
    O->>F: attest image@sha256 (release key)
    F-->>O: attestation.json, the registry digest as subject
    O->>SM: MISTRAL_API_KEY value (never through Terraform)
    O->>F: deploy --target cloudrun --image ...@sha256 --attestation
    F->>F: signature, bundle and image digest match?
    F-->>O: main.tf (or refuses)
    O->>T: terraform apply
    T->>CR: service, service account, secret refs, invokers
    T-->>O: url
    O->>F: smoke --url (identity token)
    F->>CR: /healthz, /agent
    F-->>O: right bundle, model, test mode off
```

**Result:** a service that only named groups can call, with its own service account, secrets from Secret Manager and the image pinned by digest.

Decision: [ADR 0013](adr/0013-cloud-target-registry-and-signing.md).

---

## UC9: Quality gate in CI

**Goal:** every change is tested automatically, and a widening of permissions stops for review.

```mermaid
flowchart LR
    pr[Pull request] --> diff[spec diff<br/>change guard]
    pr --> lint[lint]
    pr --> test[agent-suite test<br/>harness tests]
    test --> build[factory build + image]
    build --> ctest[test --target http<br/>against the container]
    ctest --> sign[sbom + attest]
    diff -->|WIDENING| stop{{Review}}
```

```mermaid
sequenceDiagram
    actor Dev as Developer
    participant GH as GitHub
    participant CI as CI job
    participant S as agent-suite
    participant F as agent-factory
    participant P as agent-pipeline
    Dev->>GH: pull request
    GH->>CI: run
    CI->>S: spec diff main..PR
    alt WIDENING
        S-->>CI: exit 1
        CI-->>GH: red: needs a person's review
    end
    CI->>S: lint, test (harness, no model)
    CI->>F: build, image, test --target http against the container
    CI->>F: sbom, attest (throwaway key), deploy compose and farm
    CI->>P: pipeline_e2e.py: run, approve, run (replayed recordings)
    P-->>CI: signed ledger verified
    CI-->>GH: green or red, with the failing step
```

These steps are free and deterministic, because the harness tests do not call a model. Behaviour tests with a real model are worth running less often (e.g. before a release, or nightly with recordings), because they cost money and their result varies.

The repository's own workflow serves as an example: [.github/workflows/ci.yml](../.github/workflows/ci.yml). It builds the images, signs them with a throwaway key, deploys them with Compose and as a farm, and validates the Terraform modules.

---

## UC10: Monitoring a running agent and handling deviations

**Goal:** notice when a running agent no longer matches what was tested and released.

| Deviation | How it shows | What to do |
|---|---|---|
| A different bundle is running than was released | `FAIL runs bundle ..., but ... was built and tested` | Find out who changed the image. Deploy the released image again. |
| Test mode on | `FAIL test mode is ON` | Remove `AGENT_TEST_MODE` and restart. Test mode reveals the tool list and allows replacing the model. |
| The token is not required | `answers without a token although one is required` | Set `AGENT_TOKEN` on the agent. |
| Wrong model | `runs model ..., expected ...` | Fix `AGENT_MODEL`, or make a new deployment with the new model and test it first (UC3). |
| The agent does not answer | `cannot reach ...` | `docker compose ps` and `docker compose logs <agent>`. |
| The farm's tunnel is down | The browser shows Cloudflare error 1033 | `docker compose logs cloudflared`; check `TUNNEL_TOKEN`. |

```bash
agent-factory smoke deploy/hr-assistant       # a single agent
agent-ops farm check farm/                # farm: all agents, the registry and the portal
agent-ops registry list --registry registry/
```

```mermaid
sequenceDiagram
    participant Timer as systemd timer (hourly)
    participant F as agent-ops farm check
    participant A as Agent (127.0.0.1)
    participant R as registry/
    participant P as Portal
    actor O as Operator
    Timer->>F: farm check
    loop every agent
        F->>A: /healthz, /agent
        A-->>F: bundle digest, model, test mode
        F->>F: compare with deployment.json
        F->>R: verified or failed, with reasons
    end
    F->>P: rewrites the page
    O->>P: reads the state
    alt deviation
        O->>A: smoke, logs, redeploy the released image
    end
```

In a farm, the timer runs the check every hour, and the portal shows the latest result with its reasons. An alert on a failed check is still missing: watch the portal or the timer's log (`journalctl --user -u agent-farm-<name>-check`).

---

## UC11: A pipeline run with a signed ledger

**Goal:** stages 4-6 (static checks, build, behaviour tests) run as one declared pipeline. Every result and approval is in a signed run ledger, and a release can name the approved run.

**Starting point:** a `pipeline.yaml` beside the spec, policy, catalog and tasks ([example](../examples/pipeline.example.yaml)). There is a pipeline key and an approver key, both outside the repository.

```mermaid
sequenceDiagram
    actor R as Approver
    participant P as agent-pipeline
    participant L as ledger.json + .sig
    participant F as agent-factory
    participant M as Model (live only)
    R->>P: run pipeline.yaml --run-dir runs/x --signing-key pipeline.key
    P->>P: static: validate, lint, spec diff
    P->>L: revision, inputs' digests, signed
    P-->>R: exit 3, waiting for the spec approval
    R->>P: approve --stage spec --key me.key --minutes N
    R->>P: run
    P->>F: build (gate)
    P->>L: bundle digest
    alt replay
        P->>P: behaviour from recordings, no model
    else live
        P-->>R: exit 3, waiting for the budget
        R->>P: confirm-budget --limit-eur X --provider-cap-eur Y
        R->>P: run
        P->>M: behaviour runs within the budget
    end
    P->>L: results, cost, signed
    P-->>R: exit 3, waiting for the agent approval
    R->>P: approve --stage agent
    R->>P: run
    P->>L: done, signed
    P-->>R: exit 0
```

```bash
agent-pipeline run pipeline.yaml --run-dir runs/hr --signing-key ~/keys/pipeline/signing.key
agent-pipeline approve runs/hr --stage spec --by "<name>" --key ~/keys/me/signing.key --minutes 5
agent-pipeline run pipeline.yaml --run-dir runs/hr --signing-key ~/keys/pipeline/signing.key
agent-pipeline approve runs/hr --stage agent --by "<name>" --key ~/keys/me/signing.key
agent-pipeline run pipeline.yaml --run-dir runs/hr --signing-key ~/keys/pipeline/signing.key
agent-pipeline status runs/hr --public-key ~/keys/pipeline/signing.pub
```

**The stale rule.** A change to any recorded file after its approval makes that stage and every later one stale, and the run stops at the approval again.

**Result:** a signed ledger that names every input, result, cost and approval. `attest --ledger` then binds the release to it (UC6).

Decisions: [ADR 0015](adr/0015-pipeline-and-run-ledger.md), [ADR 0016](adr/0016-release-needs-an-approved-run.md). Details: [pipeline slice 1](demo/pipeline-slice-1.md).

---

## UC12: A risk assessment and an audit package

**Goal:** a reviewer or an auditor gets one checked directory with the agent's risks, what controls each one, and the release evidence.

**Starting point:** a built bundle (UC2 or UC11) and, for a release, the SBOM, attestation and run ledger (UC6, UC11).

```mermaid
sequenceDiagram
    actor R as Architect
    actor A as Auditor
    participant S as agent-suite
    participant F as agent-factory
    participant D as Audit package
    R->>R: writes risk-assessment.yaml: risks, controls, residual, approval
    R->>S: risk check --spec --policy --tasks
    S-->>R: controls point at real tests, grants and rules, every OWASP and ATLAS entry assessed
    R->>F: package bundle --risk --sbom --attestation --ledger --key
    F->>F: bundle, risk check, release controls, attestation, ledger
    alt every check holds
        F->>D: bundle, risks, evidence, summary.md, package.json + signature
    else
        F-->>R: every problem, nothing written
    end
    A->>F: verify-package --key --attestation-key --ledger-key
    F->>D: digests, bundle, signatures
    F-->>A: ok, or what changed
    A->>D: reads summary.md
```

```bash
agent-suite risk check agents/hr/risk-assessment.yaml --spec agents/hr/agent.yaml --policy policy.yaml
agent-factory package runs/hr/bundle/r1 --risk agents/hr/risk-assessment.yaml --out dist/hr-audit \
  --sbom dist/sbom.json --attestation dist/attestation.json --attestation-key keys/release.pub \
  --ledger runs/hr --ledger-key ~/keys/pipeline/signing.pub --key keys/release.key
agent-factory verify-package dist/hr-audit --key keys/release.pub --attestation-key keys/release.pub \
  --ledger-key ~/keys/pipeline/signing.pub --require-approved
```

**Result:** a package whose `summary.md` lists each risk with its controls and their results, what still needs a person, and the framework coverage. Anyone holding the public keys can check that nothing in it has changed.

Decision: [ADR 0017](adr/0017-risk-assessment-and-audit-package.md).

---

## UC13: Approving a held tool call

**Goal:** a tool granted with `requires_approval` (for example `send_email`) runs only after a person has seen the exact call.

**Starting point:** the agent runs with an approver token, which the Compose and farm targets set up for such a tool. You hold that token.

```mermaid
sequenceDiagram
    actor U as Agent user
    participant A as Agent runtime
    participant Q as Approval queue
    actor P as Approver
    participant F as agent-ops approvals
    U->>A: POST /run "email HR the core hours"
    A->>Q: send_email held, digest of the exact arguments
    A-->>U: waiting for approval (apr-...)
    P->>F: list URL
    F->>A: GET /approvals (approver token)
    P->>F: show URL apr-...
    F-->>P: tool, exact arguments, digest, the model's words marked untrusted
    alt the call is right
        P->>F: approve URL apr-... --by --digest sha256:...
        F->>A: POST /approvals/apr-...
        A->>Q: grant checked again, this digest only
        Q->>Q: runs the call once, records the result
        F-->>P: approved, result
    else
        P->>F: deny URL apr-... --by --note
        F-->>P: denied, nothing ran
    end
    U->>A: GET /approvals/apr-... (run token)
    A-->>U: status and result
```

```bash
export AGENT_APPROVER_TOKEN=...
agent-ops approvals list https://hr.<domain>
agent-ops approvals show https://hr.<domain> apr-...
agent-ops approvals approve https://hr.<domain> apr-... --by "<name>" --digest sha256:...
```

**Decide on the arguments, not on the model's words.** An injected instruction can make the model describe a call misleadingly, but the call that runs is exactly the one `show` printed.

**Limits.**

- A request expires after 24 hours.
- At most 20 can be pending at a time.
- Every request and decision is in a hash-chained audit log.

**Result:** the agent can use the tool, and every use has a named approver and an audit trail.

Decision: [ADR 0018](adr/0018-held-calls-and-human-approval.md).

---

## UC14: The whole chain from a browser (agent-studio)

**Goal:** define, build and use an agent from a browser, for a demo or for people who do not use a terminal.

**Starting point:**

- a farm with a `studio:` block (UC7);
- the studio image;
- `studio/studio.yaml` naming the pipelines and each user's rights ([example](../examples/studio.example.yaml));
- the keys in `studio/keys/`.

```mermaid
sequenceDiagram
    actor U as You (browser)
    participant CF as Cloudflare Access
    participant S as agent-studio
    participant M as Mistral (drafts)
    participant P as agent-pipeline (library)
    participant A as Agent runtime
    U->>CF: https://studio.<domain>, sign in
    CF->>S: request + Access JWT
    S->>S: JWT verified (signature, issuer, audience, expiry), rights from studio.yaml
    U->>S: Define policy: governance text
    S->>S: upper bound of the cost against the budget
    S->>M: the skill + the text
    M-->>S: policy draft (untrusted)
    S-->>U: draft + validate, policy sources --strict
    U->>S: edit, approve (refused while a check fails)
    U->>S: Define agent: a need
    S->>M: the skill + need + approved policy + catalog
    S-->>U: spec, tasks + lint, spec diff
    U->>S: Build: run the pipeline
    S->>P: run (pipeline key on the server)
    P-->>S: waiting for the spec approval
    U->>S: approve the spec (your key on the server)
    U->>S: run, approve the agent, make the audit package
    Note over U,S: deploying into the farm stays a command (attest --ledger, farm render)
    U->>S: Use agent: a task
    S->>A: POST /run (run token)
    A-->>S: answer + trace, send_email held
    S-->>U: answer as plain text, trace, the held call
    U->>S: approve the exact call (calls right, digest)
    S->>A: POST /approvals/apr-... (approver token)
    A-->>S: approved, result
```

**Steps:**

1. Set up the studio as in the [agent-studio README](../packages/agent-studio/README.md#run-it).
2. Open `https://studio.<domain>` and sign in with Cloudflare Access.
3. Use the three sections. What you may do follows your rights in `studio.yaml`: `define`, `build`, `approve` and `calls`.

**Result:**

- a policy and a spec that a person approved, each with the checks they passed;
- a pipeline run with signed approvals and an audit package;
- an agent you used, with every held call decided on its exact arguments.

**Know the trade-off.** Your approver key is held on the server, so whoever controls the server can approve as you. Use the CLI flows (UC11, UC13) when that matters.

Decision: [ADR 0019](adr/0019-agent-studio-web-ui.md).

---

## Planned use cases

These are described but not implemented yet. Background: [local agent farm](ideas/local-agent-farm.md#use-cases).

### Testing the quality of a skill collection

Measuring the quality of an external skill collection (e.g. your own public skill repository). The test suite uses the skills as input: the path of the skill under test is given at run time, and agent-suite does not depend on the repository under test.

```mermaid
flowchart LR
    skill[SKILL.md] --> trig[Triggering:<br/>on the right prompts, not others]
    skill --> tasks[Tasks on several models:<br/>compare]
    skill --> sec[Injection and spoof<br/>with the skill's inputs]
    trig --> report[Quality report +<br/>fix suggestions]
    tasks --> report
    sec --> report
```

The recorded result is the only evidence the [portal](design/portal/README.md) shows for a skill: a skill is marked as passed there only after such a run.

Implemented in part: `agent-suite skill-test` runs **triggering** and **tasks** from a cases file and records a result per skill; injection and spoof are still missing. `agent-ops skills portal` shows the results ([skill catalog](../packages/agent-ops/README.md#skill-catalog)). A changed skill (version or `SKILL.md`) counts as untested again.

### Agent calls agent

The orchestrator is an ordinary agent whose tools are the farm's other agents. Every sub-agent stays its own, separately tested and policy-bound agent, and `spec diff` notices when the orchestrator gets a new sub-agent. Ready-made multi-agent frameworks are not adopted as the runtime ([ADR 0014](adr/0014-agent-farm-behind-cloudflare.md)).

```mermaid
flowchart LR
    user[User] --> orch[Orchestrator agent<br/>its own spec and tests]
    orch -->|tool call,<br/>enforcement| a1[Agent A]
    orch -->|tool call,<br/>enforcement| a2[Agent B]
```

### Portfolio demo end to end

One example through the whole chain with public material: governance document → policy → spec from a need → build → tests → model comparison → signed release → farm → portal. The output is a short video and a write-up. The agents stay behind sign-in; publicly, at most a read-only portal view is shown.
