# Demand planning: interview framework

Status: **proposal for review**, alongside the [three proposals](README.md). Nothing here is code. Purpose: turn review question 1 ("who is the first outside user") from a stated lean into evidence, and formulate the goals for the first slice from that evidence instead of from opinion.

## Why interviews before goals

The end-to-end run (PR #20, report in `docs/demo/end-to-end.md`) proved the process works for us. It did not prove that anyone else needs it, or which of A, B and C they need. Goals set before that evidence are guesses; this framework collects the evidence in a structured, repeatable way.

## Current phase: one maintainer

There are no other users yet, so the maintainer's interviews (S0) are the only source. In this phase:

- Decisions may rest on S0 alone, and each one says so.
- The segment targets and the decision rules below are not required; they apply when there are people in S1-S3 to ask.
- The order rule still applies to later interviews: ask about pains before showing any proposal.

## Segments and sample

| Segment | Maps to | Who they are | Target |
|---|---|---|---|
| S1 | A | Teams that already have agent or skill repositories with CI | 5-8 interviews |
| S2 | B | Organisations that want a governed path from governance documents to a released agent | 3-5 interviews |
| S3 | C | Companies that would self-host a service with identities and approvals | 2-3 interviews |
| S0 | all | Maintainers of this repository (baseline: what we ourselves needed) | 2-3 interviews |

Saturation rule: within a segment, stop after two consecutive interviews that add no new pain point or requirement.

## Run of the interview (45-60 min)

1. **Context (10 min).** Role, team, which agents and skills exist, where they run, who approves what today.
2. **One real run, walked through (15 min).** Take one agent from need to release and map it onto the [nine stages](README.md#the-stage-model-shared-by-all-three-proposals): which stages exist, which are manual, where the approvals are, where the run state lives.
3. **Pain and incidents (15 min).** The last time something went wrong or was expensive: a bad release, a manual step that broke, behaviour tests that cost money on every pull request, a skill that could not run headless.
4. **Reaction to the proposals (10 min).** Show the stage model and the flowchart. Per proposal: would you use this, where would it run, what would stop you.
5. **Constraints (5 min).** Hosting (cloud or on-prem), licence, secrets and model keys, network restrictions, procurement.
6. **Their goals (5 min).** "If this existed in six months, what would success look like, and how would you measure it?"

## Question bank

Open questions; do not pitch. Core set per segment:

- **S1:** Which checks run on your pull requests today, and which are missing? What would you add in one step? What would a PR comment or report page have to show for you to trust it? Would a recorded behaviour run be acceptable as gate evidence, and under what conditions (model, date, spec digest)?
- **S2:** Who approves a policy, a need, a spec today, and how is that recorded? What breaks when the chain is run by hand? Would a declared pipeline file plus a run ledger replace your hand-kept run log? What must be automatable without a person (stages 1-3)?
- **S3:** What would a self-hosted service have to offer before you would run it instead of files and CI? Hard requirements: identity provider, data residency, audit log?
- **All segments:** Are skills first-class subjects alongside agents? Which licence would you accept (open source, source-available, closed)? What is the one thing that must be true for you to adopt?

## From answers to goals

1. Build a demand matrix: segment x proposal x {pains named, severity 1-5, willingness to adopt, constraints}.
2. Apply the decision rules below to choose the first slice, and state the choice with its evidence in the PR.
3. Formulate 2-3 goals for the chosen slice from the interviewees' own success measures, each with a baseline and a target. Examples:
   - A: "N external repositories run `agent-suite ci` on every pull request"; "gate feedback on a PR in under 10 minutes at zero model cost via replay".
   - B: "stages 4-6 run headless from one `pipeline.yaml` and write the run ledger"; "every approval recorded in the ledger with approver and time".
   - Either slice: "gaps 5 and 6 from the e2e report closed" (reserving a call for the final answer, injection tests through tool results).
4. Record evidence, not opinions: every goal cites the interviews that motivated it.

### Decision rules (draft; confirm with the data)

- **A first** if at least 5 of S1 name static-check or replay pain and would add a single CI step.
- **B first** if S2 interviews show multi-stage manual approvals (more than one approval per release) and a hand-kept run log.
- **C only** if at least 3 of S3 have a dedicated platform team, hard hosting constraints, and would actually operate the service. Otherwise defer C with a revisit trigger: several users needing one shared record.

## Practicalities

- Consent and recording: ask before recording; keep notes, not raw recordings, in the repository.
- Never collect secrets, keys or customer data in the answers; anonymise teams in the written summary.
- Interview in the interviewee's language; the summaries committed here are in English per repo rules.
- Results land in this folder as `demand-findings.md` and answer review questions 1-4 in the PR with evidence.
