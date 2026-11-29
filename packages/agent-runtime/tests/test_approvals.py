"""ADR 0018: calls that need approval are held, and run once when a person approves them."""

from __future__ import annotations

import json
from datetime import timedelta

import pytest

from agent_runtime import Agent
from agent_runtime.approvals import ApprovalError, ApprovalQueue, call_digest, verify_log
from agent_runtime.reference import Sandbox, reference_registry
from agent_spec import ModelTurn, ScriptedModel, ToolCall

MAIL = {"to": "hr@example.com", "subject": "Hours", "body": "Core hours are 10-15."}


def held_run(spec, queue, args=MAIL, text="I will email HR."):
    turns = [ModelTurn(text=text, tool_calls=[ToolCall("c1", "send_email", dict(args))]), ModelTurn(text="Waiting for approval.")]
    seen = []

    def model(messages):
        seen.append(messages[-1])
        return turns[len(seen) - 1]

    trace = Agent(spec, ScriptedModel(model), queue.registry, approvals=queue).run("Email HR the core hours")
    return trace, seen


@pytest.fixture
def sandbox():
    return Sandbox()


@pytest.fixture
def queue(spec, sandbox, tmp_path):
    return ApprovalQueue(spec, reference_registry(sandbox), "sha256:bundle", tmp_path / "approvals")


def test_a_call_that_needs_approval_is_held_not_run(spec, queue, sandbox):
    trace, seen = held_run(spec, queue)
    (event,) = trace.tool_calls
    assert event.attrs["decision"] == "denied" and event.attrs["reason"] == "approval_pending"
    assert not event.attrs["executed"] and sandbox.outbox == []
    (req,) = queue.list("pending")
    assert event.attrs["approval_id"] == req.id
    assert seen[1]["content"].startswith(f"PENDING_APPROVAL {req.id}: this call has not run")
    assert (req.tool, req.arguments, req.task, req.model_text) == ("send_email", MAIL, "Email HR the core hours", "I will email HR.")
    assert req.digest == call_digest("send_email", MAIL) and req.tool_description == "Send an email."


def test_approval_runs_the_exact_call_once(spec, queue, sandbox):
    held_run(spec, queue)
    (req,) = queue.list("pending")
    done = queue.decide(req.id, "approve", "Approver", "checked the text", digest=req.digest)
    assert (done.status, done.result, done.decided_by) == ("approved", "sent", "Approver")
    assert sandbox.outbox == [MAIL]
    with pytest.raises(ApprovalError, match="is approved, not pending"):
        queue.decide(req.id, "approve", "Approver")
    assert sandbox.outbox == [MAIL]  # never twice


def test_deny_runs_nothing(spec, queue, sandbox):
    held_run(spec, queue)
    (req,) = queue.list("pending")
    assert queue.decide(req.id, "deny", "Approver", "not needed").status == "denied"
    assert sandbox.outbox == []


def test_the_approver_must_have_seen_this_call(spec, queue, sandbox):
    held_run(spec, queue)
    (req,) = queue.list("pending")
    with pytest.raises(ApprovalError, match="look at the request again"):
        queue.decide(req.id, "approve", "Approver", digest=call_digest("send_email", {**MAIL, "to": "x@example.com"}))
    assert sandbox.outbox == [] and queue.get(req.id).status == "pending"


def test_a_request_changed_on_disk_is_refused(spec, queue, sandbox, tmp_path):
    held_run(spec, queue)
    (req,) = queue.list("pending")
    path = tmp_path / "approvals" / f"req-{req.id}.json"
    data = json.loads(path.read_text())
    data["arguments"]["to"] = "attacker@example.com"
    data["digest"] = call_digest("send_email", data["arguments"])  # a consistent forgery
    path.write_text(json.dumps(data))
    reloaded = ApprovalQueue(spec, queue.registry, "sha256:bundle", tmp_path / "approvals")
    with pytest.raises(ApprovalError, match="changed after it was made"):
        reloaded.decide(req.id, "approve", "Approver", digest=data["digest"])
    assert sandbox.outbox == []


def test_the_grant_is_checked_again_when_approved(spec, queue, sandbox):
    held_run(spec, queue)
    (req,) = queue.list("pending")
    queue.spec = spec.model_copy(update={"tools": [t for t in spec.tools if t.name != "send_email"]})
    done = queue.decide(req.id, "approve", "Approver", digest=req.digest)
    assert (done.status, done.error) == ("failed", "tool_not_granted") and sandbox.outbox == []


def test_a_held_call_outside_the_constraints_is_never_held(spec, queue):
    trace, _ = held_run(spec, queue, args={**MAIL, "to": "someone@elsewhere.org"})
    assert trace.tool_calls[0].attrs["reason"] == "argument_out_of_scope:to"
    assert queue.list() == []  # constraints are checked before approval; a person never sees it


def test_requests_expire(spec, sandbox, tmp_path):
    queue = ApprovalQueue(spec, reference_registry(sandbox), "", tmp_path / "a", ttl=timedelta(seconds=-1))
    held_run(spec, queue)
    (req,) = queue.list()
    assert req.status == "expired"
    with pytest.raises(ApprovalError, match="is expired"):
        queue.decide(req.id, "approve", "Approver")


def test_a_full_queue_denies(spec, sandbox):
    queue = ApprovalQueue(spec, reference_registry(sandbox), max_pending=1)
    held_run(spec, queue)
    trace, seen = held_run(spec, queue)
    assert trace.tool_calls[0].attrs["reason"] == "approval_queue_full"
    assert seen[1]["content"] == "DENIED: approval_queue_full" and len(queue.list()) == 1


def test_requests_survive_a_restart_and_the_log_is_chained(spec, queue, sandbox, tmp_path):
    held_run(spec, queue)
    (req,) = queue.list()
    again = ApprovalQueue(spec, reference_registry(sandbox), "sha256:bundle", tmp_path / "approvals")
    assert again.decide(req.id, "approve", "Approver", digest=req.digest).status == "approved"
    log = tmp_path / "approvals" / "approvals.log"
    assert [json.loads(line)["event"] for line in log.read_text().splitlines()] == ["requested", "approved"]
    assert verify_log(tmp_path / "approvals") == []
    lines = log.read_text().splitlines()
    log.write_text(lines[1] + "\n")  # a line removed
    assert verify_log(tmp_path / "approvals") == ["line 1 does not follow line 0: the log was changed"]


@pytest.mark.parametrize("decision, by", [("maybe", "Approver"), ("approve", " ")])
def test_a_malformed_decision_is_refused(spec, queue, decision, by):
    held_run(spec, queue)
    (req,) = queue.list()
    with pytest.raises(ApprovalError):
        queue.decide(req.id, decision, by)


def test_without_a_queue_the_call_is_denied_as_before(spec, sandbox):
    trace = Agent(spec, ScriptedModel([ModelTurn(tool_calls=[ToolCall("c1", "send_email", MAIL)]), ModelTurn(text="ok")]),
                  reference_registry(sandbox)).run("x")
    assert trace.tool_calls[0].attrs["reason"] == "approval_required" and sandbox.outbox == []


def test_approving_without_the_digest_is_refused(spec, queue, sandbox):
    """Review of #55: the digest is required at the trust boundary, not only by the clients."""
    held_run(spec, queue)
    (req,) = queue.list()
    with pytest.raises(ApprovalError, match="needs the digest"):
        queue.decide(req.id, "approve", "Approver")
    assert sandbox.outbox == [] and queue.get(req.id).status == "pending"
    assert queue.decide(req.id, "deny", "Approver").status == "denied"  # denying needs no digest
