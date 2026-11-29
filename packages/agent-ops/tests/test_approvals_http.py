"""ADR 0018: a running agent's approval endpoints, and `agent-ops approvals`."""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request

import pytest

from agent_factory.cli import main as factory
from agent_ops.cli import main
from agent_runtime import AgentService, serve
from agent_spec import ModelTurn, ScriptedModel, ToolCall

MAIL = {"to": "hr@example.com", "subject": "Hours", "body": "Core hours are 10-15."}


@pytest.fixture
def bundle(tmp_path, repo_root, capsys):
    out = tmp_path / "bundle"
    assert factory(["build", str(repo_root / "examples" / "reference-agent.yaml"), "--out", str(out),
                 "--policy", str(repo_root / "examples" / "org-policy.yaml")]) == 0
    capsys.readouterr()
    return out


def mailing_model():
    def turn(messages):
        if messages[-1]["role"] == "user":
            return ModelTurn(text="Sending it.", tool_calls=[ToolCall("c1", "send_email", MAIL)])
        return ModelTurn(text="It is waiting for approval.")

    model = ScriptedModel(turn)
    model.name = "scripted:test"
    return model


@pytest.fixture
def agent(bundle, tmp_path):
    service = AgentService(bundle, mailing_model(), token="run-token", approver_token="approver-token",
                           approvals_dir=tmp_path / "approvals")
    server = serve(service, port=0, host="127.0.0.1")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield {"url": f"http://127.0.0.1:{server.server_address[1]}", "service": service}
    server.shutdown()


def call(url, token, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers={"Authorization": f"Bearer {token}"},
                                 method="POST" if data is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


def held(agent):
    status, out = call(agent["url"] + "/run", "run-token", {"task": "Email HR the core hours"})
    assert status == 200
    (event,) = [e for e in out["trace"]["events"] if e["kind"] == "tool_call"]
    return event["attrs"]["approval_id"]


def test_the_run_token_cannot_approve(agent):
    rid = held(agent)
    assert call(agent["url"] + "/approvals", "run-token")[0] == 401
    assert call(agent["url"] + f"/approvals/{rid}", "run-token", {"decision": "approve", "by": "me"})[0] == 401
    status, req = call(agent["url"] + f"/approvals/{rid}", "run-token")  # but may follow its own request
    assert status == 200 and req["status"] == "pending"


def test_an_approver_sees_and_approves_the_exact_call(agent):
    rid = held(agent)
    status, pending = call(agent["url"] + "/approvals?status=pending", "approver-token")
    assert status == 200 and [r["id"] for r in pending] == [rid] and pending[0]["arguments"] == MAIL
    status, done = call(agent["url"] + f"/approvals/{rid}", "approver-token",
                        {"decision": "approve", "by": "Approver", "digest": pending[0]["digest"]})
    assert (status, done["status"], done["result"]) == (200, "approved", "sent")
    assert call(agent["url"] + f"/approvals/{rid}", "approver-token", {"decision": "approve", "by": "Approver"})[0] == 409
    assert call(agent["url"] + "/approvals/apr-nope", "approver-token")[0] == 404
    assert call(agent["url"] + "/agent", "run-token")[1]["approvals"] is True


def test_the_cli_shows_the_call_and_needs_its_digest(agent, monkeypatch, capsys):
    rid = held(agent)
    monkeypatch.setenv("AGENT_APPROVER_TOKEN", "approver-token")
    assert main(["approvals", "list", agent["url"]]) == 0
    assert rid in capsys.readouterr().out
    assert main(["approvals", "show", agent["url"], rid]) == 0
    shown = capsys.readouterr().out
    assert '"to": "hr@example.com"' in shown and "the model's own words (untrusted" in shown
    digest = next(line.split()[1] for line in shown.splitlines() if line.startswith("digest:"))
    assert main(["approvals", "approve", agent["url"], rid, "--by", "Approver", "--digest", "sha256:" + "0" * 64]) == 1
    assert "look at the request again" in capsys.readouterr().err
    assert main(["approvals", "approve", agent["url"], rid, "--by", "Approver", "--digest", digest]) == 0
    assert "result:   sent" in capsys.readouterr().out


def test_the_cli_needs_the_approver_token(agent, monkeypatch, capsys):
    monkeypatch.delenv("AGENT_APPROVER_TOKEN", raising=False)
    assert main(["approvals", "list", agent["url"]]) == 1
    assert "set the approver token" in capsys.readouterr().err


def test_without_an_approver_token_approvals_are_off(bundle):
    service = AgentService(bundle, mailing_model(), token="t")
    assert service.approvals is None and service.card()["approvals"] is False
    with pytest.raises(RuntimeError, match="approver token must differ"):
        AgentService(bundle, mailing_model(), token="same", approver_token="same")


def test_a_scripted_test_run_never_queues(bundle):
    service = AgentService(bundle, None, test_mode=True, token="t", approver_token="a")
    status, out = service.run({"task": "x", "scripted_turns": [{"tool_calls": [{"id": "c", "name": "send_email", "arguments": MAIL}]}]})
    (event,) = [e for e in out["trace"]["events"] if e["kind"] == "tool_call"]
    assert event["attrs"]["reason"] == "approval_required" and service.approvals.list() == []


def test_without_a_run_token_only_the_approver_reads_requests(bundle, tmp_path):
    service = AgentService(bundle, mailing_model(), token="", approver_token="approver-token")
    server = serve(service, port=0, host="127.0.0.1")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        rid = held({"url": url, "service": service})
        assert call(url + f"/approvals/{rid}", "")[0] == 401  # the id alone is not a credential
        assert call(url + f"/approvals/{rid}", "approver-token")[0] == 200
    finally:
        server.shutdown()


@pytest.mark.parametrize("body", [{"decision": "approve"}, {"decision": "approve", "by": 3},
                                  {"decision": "approve", "by": "A", "digest": 5}, {"decision": ["approve"], "by": "A"}])
def test_a_malformed_decision_body_is_a_400(agent, body):
    rid = held(agent)
    assert call(agent["url"] + f"/approvals/{rid}", "approver-token", body)[0] == 400


@pytest.mark.parametrize("value", ["soon", "0", "-3"])
def test_a_bad_approval_ttl_is_a_clean_refusal(bundle, monkeypatch, capsys, value):
    from agent_runtime.server import main as server_main

    monkeypatch.setenv("AGENT_BUNDLE", str(bundle))
    monkeypatch.delenv("AGENT_MODEL", raising=False)
    monkeypatch.setenv("AGENT_APPROVAL_TTL_HOURS", value)
    assert server_main() == 2
    assert "AGENT_APPROVAL_TTL_HOURS must be a positive number" in capsys.readouterr().err
