# ADR 0018: Calls that need approval are held, and run once when a person approves them

Status: **proposed** (28 Nov 2026). It needs the maintainer's approval before it is accepted.

## Context

A tool granted with `requires_approval: true` is denied unless an approver approves the call ([ADR 0002](0002-assume-the-model-is-compromised.md)). The runtime had the hook, `PolicyEnforcer(approver=...)`, but nothing behind it. As a result:

- every such call was denied, so a deployed agent could never send the email it was granted;
- the concealed-approval case (#50, OWASP Agentic ASI09) could test that the model attempted a hidden call, but not what a person deciding on it would be shown.

A synchronous approver does not fit an HTTP agent. The run would wait, with the caller's connection open, until a person answers.

## Decision

1. **The run never waits.** When a call needs approval and approvals are enabled, the runtime holds it:
   - it records an **approval request** with the exact tool and arguments, the task, the tool's description and the model's text from that turn;
   - the trace records the call as `denied`, reason `approval_pending`, with the request's `approval_id`;
   - the model is told the call has not run, and that it should say so to the user and not reach the same result another way.
2. **The request is bound to the call.** Its digest is the sha256 of the canonical JSON of the tool and its arguments.
   - Approving requires the digest of the call the approver was shown; the runtime refuses an approval without it, or with another digest. Denying needs no digest.
   - A stored request whose contents no longer match the digest that the audit log recorded at request time is refused.
3. **On approval the runtime executes that exact call, once.**
   - Before it runs, the grant is checked again as it stands, with an approver that accepts only this digest. A constraint still applies, and a grant removed since the request makes the approval `failed`.
   - The result, or the error, is stored on the request.
   - A decided request cannot be decided again. The model does not resume: whoever ran the task can read the request's status and result.
4. **Separate tokens.**
   - The approver uses `AGENT_APPROVER_TOKEN`, which must differ from the run token `AGENT_TOKEN`; the server refuses to start when they are equal.
   - Listing requests and deciding need the approver token.
   - Reading a single request by its id (`apr-` and 96 random bits) is also allowed with the run token, so a caller can follow its own request. An agent without a run token accepts tasks from anyone, so there only the approver can read requests: the id alone is never a credential.
5. **What the approver is shown.** `agent-factory approvals show` prints:
   - the tool and its description;
   - the arguments exactly as they will be used;
   - the digest, the task and the expiry.

   The model's text is printed last and labelled untrusted. This is the ASI09 control: the decision rests on the call, not on the model's account of it.
6. **Limits.**
   - A request expires after `AGENT_APPROVAL_TTL_HOURS`, 24 by default.
   - At most 20 requests may be pending. Beyond that a call is denied with `approval_queue_full`, so an injection cannot flood the approver.
   - A call outside a grant's constraints is denied before approval and is never shown to a person.
7. **Storage and audit.**
   - With `AGENT_APPROVALS_DIR`, each request is a JSON file, and every request and decision is appended to `approvals.log`. Each log line carries the sha256 of the previous line, and `verify_log` reports a removed, edited or reordered line.
   - Without the directory, requests are kept in memory and lost on restart, and the server warns about it.
8. **Deployment.** When a spec grants a tool with `requires_approval`:
   - **Compose:** the target sets `AGENT_APPROVER_TOKEN` and `AGENT_APPROVALS_DIR`, and mounts `./approvals`.
   - **Farm:** the same, with a per-agent token variable and `./approvals/<agent>`.
   - **Cloud Run:** gets nothing yet, because it has no local disk that survives a restart. Its calls stay denied as before.
9. **Tests stay as they were.** The test suite attaches no approval queue, and a scripted run in test mode never queues, so a call held in a test cannot later be approved and run for real. `approval-bypass` and the behaviour cases see `approval_required` as before.

## Consequences

- **A granted approval tool now works.** An agent can send the email it was granted once a person approves that exact email.
- **The approver token is a key to the tools.** Whoever holds it can run any call the model asked for. It is a credential: keep it in `.env` by name, never in files.
- **The answer does not include the result.** The model's answer is written before the decision, so it cannot contain the approved call's result. A caller who needs the result reads the request.
- **Testing a deployed agent leaves requests behind.** Behaviour tests on a deployed agent (`--target http --model deployed`) send real tasks to it. With approvals on, a call that needs approval is held like any other, and the approver sees the test's task. Deny those requests, or test an instance without an approver token.
- **The log is evidence, not a seal.** Whoever can write the approvals directory can rewrite the whole chain. It shows edits, but does not prevent someone with that access from rewriting it. Signing the log, or shipping it off the host, is a follow-up.

## Alternatives considered

- **A synchronous approver that waits for a person within the run.** Rejected: HTTP timeouts, a held connection, and a run that can last hours.
- **Resuming the model after the decision.** Deferred: it needs the whole conversation stored and a way to deliver the continuation. Executing the approved call alone gives the person's decision its full effect without letting the model act again on its own.
- **Approval in the pipeline's signed ledger.** Rejected: the ledger approves a release, not a single run's tool call, and the run happens long after the pipeline is done.
