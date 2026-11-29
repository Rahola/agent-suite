"""Issue #27: the approval command. Approvals are signed by a listed approver and recorded by the next run."""

from __future__ import annotations

import base64
import hashlib
import json

import pytest

from agent_factory import keygen, load_public_key, sign_envelope, verify_envelope
from agent_pipeline import approvals
from agent_pipeline.cli import main
from agent_pipeline.runner import EXIT_USAGE, EXIT_WAITING, load
from agent_factory import verified_ledger


def files_digest(*folders):
    return {str(p): hashlib.sha256(p.read_bytes()).hexdigest()
            for folder in folders for p in sorted(folder.rglob("*")) if p.is_file()}


def without_behaviour(work) -> None:
    path = work["pipeline"]
    text = path.read_text(encoding="utf-8")
    path.write_text(text[: text.index("  - behaviour:")], encoding="utf-8")


def test_approving_the_spec_lets_the_next_run_go_on_to_build(work, go, approve):
    without_behaviour(work)
    assert go(work).code == EXIT_WAITING
    assert go(work).code == EXIT_WAITING  # without an approval it stays waiting
    assert approve(work) == 0
    result = go(work)
    assert result.code == 0, result.lines
    assert any("static: revision 1 approved by Example Approver" in line and "signature verified" in line for line in result.lines)
    ledger = verified_ledger(work["run"])
    assert ledger.latest("static").status == "approved"
    assert ledger.latest("build").status == "passed"


def test_the_record_holds_by_at_and_the_approved_digests_and_verifies(work, go, approve):
    go(work)
    assert approve(work, note="checked the tool grants", minutes=12) == 0
    go(work)
    ledger = verified_ledger(work["run"])
    rev = ledger.latest("static")
    a = rev.approval
    assert a.by == "Example Approver" and a.at is not None and a.note == "checked the tool grants" and a.minutes == 12
    spec = (work["src"] / "reference-agent.yaml").read_bytes()
    assert [(d.path, d.sha256) for d in a.approved] == [("reference-agent.yaml", hashlib.sha256(spec).hexdigest())]
    # The ledger alone is enough to check the approval against the approver's public key.
    pub = load_public_key(work["src"] / "keys/example-approver.pub")
    envelope = {"payloadType": approvals.PAYLOAD_TYPE,
                "payload": base64.b64encode(approvals.payload(ledger.run, "static", rev.revision, a)).decode(),
                "signatures": [{"keyid": a.keyid, "sig": a.signature}]}
    assert verify_envelope(envelope, approvals.PAYLOAD_TYPE, pub)
    from agent_spec import ApprovalRecord

    ApprovalRecord.model_validate_json(approvals.payload(ledger.run, "static", rev.revision, a))  # agent_spec.records
    (event,) = ledger.events
    assert (event.action, event.stage, event.revision, event.by, event.minutes) == ("approve", "static", 1, "Example Approver", 12)


def test_approving_changes_no_file_but_writes_its_own_record(work, go, approve):
    go(work)
    before = files_digest(work["src"], work["run"])
    assert approve(work) == 0
    after = files_digest(work["src"], work["run"])
    new = set(after) - set(before)
    assert {k: v for k, v in after.items() if k in before} == before
    assert new == {str(work["run"] / "approvals" / "static-r1.json")}


def test_approving_a_failed_stage_is_refused(work, go, edit, approve, capsys):
    edit(work["src"] / "reference-agent.yaml", "requires_approval: true", "requires_approval: false")
    go(work)
    assert approve(work) == EXIT_USAGE
    assert "is failed, not waiting for approval" in capsys.readouterr().err


def test_approving_when_the_spec_changed_since_the_checks_is_refused(work, go, edit, approve, capsys):
    go(work)
    edit(work["src"] / "reference-agent.yaml", "max_steps: 8", "max_steps: 7")
    assert approve(work) == EXIT_USAGE
    err = capsys.readouterr().err
    assert "no longer matches its files" in err and "run the pipeline again" in err


def test_approving_a_stale_or_approved_stage_is_refused(work, go, edit, approve, capsys):
    go(work)
    assert approve(work) == 0
    assert approve(work) == EXIT_USAGE
    assert "already has an approval" in capsys.readouterr().err
    go(work)
    assert approve(work) == EXIT_USAGE
    assert "is approved, not waiting for approval" in capsys.readouterr().err
    ledger = verified_ledger(work["run"])
    ledger.stages["static"][-1] = ledger.stages["static"][-1].model_copy(update={"status": "stale", "approval": None})
    with pytest.raises(approvals.ApprovalError, match="is stale, not waiting for approval: an input changed"):
        approvals.create(ledger, load(work["pipeline"]), work["src"], work["run"], "spec", work["approver"], work["approver_key"])


def test_spec_change_after_approval_stops_the_run_at_the_spec_approval_again(work, go, edit, approve):
    go(work)
    approve(work)
    go(work)
    edit(work["src"] / "reference-agent.yaml", "max_steps: 8", "max_steps: 7")
    result = go(work)
    assert result.code == EXIT_WAITING
    ledger = verified_ledger(work["run"])
    assert [r.status for r in ledger.stages["static"]] == ["stale", "waiting-approval"]
    assert ledger.stages["static"][0].approval is not None
    assert any(line.startswith("build: not started") for line in result.lines)


def test_an_approval_made_before_a_spec_change_is_not_recorded(work, go, edit, approve):
    go(work)
    approve(work)
    edit(work["src"] / "reference-agent.yaml", "max_steps: 8", "max_steps: 7")
    result = go(work)
    assert result.code == EXIT_WAITING
    assert verified_ledger(work["run"]).latest("static").approval is None


def test_unlisted_name_or_a_key_not_listed_for_that_name_is_refused(work, go, approve, tmp_path, capsys):
    go(work)
    assert approve(work, by="Somebody Else") == EXIT_USAGE
    assert "not a listed approver" in capsys.readouterr().err
    other, _ = keygen(tmp_path / "other")
    assert approve(work, key=other) == EXIT_USAGE
    assert "is not the key listed for 'Example Approver'" in capsys.readouterr().err
    assert not (work["run"] / "approvals").exists()


def test_a_forged_or_edited_approval_file_stops_the_run(work, go, approve, tmp_path):
    go(work)
    assert approve(work) == 0
    path = work["run"] / "approvals" / "static-r1.json"
    envelope = json.loads(path.read_text(encoding="utf-8"))
    record = json.loads(base64.b64decode(envelope["payload"]))
    record["note"] = "edited afterwards"
    envelope["payload"] = base64.b64encode(json.dumps(record).encode()).decode()
    path.write_text(json.dumps(envelope), encoding="utf-8")
    result = go(work)
    assert result.code == EXIT_USAGE and "does not verify" in "\n".join(result.lines)

    # Signed properly, but with a key that is not the listed one.
    from agent_factory import load_private_key

    other, _ = keygen(tmp_path / "forger")
    record["note"] = None
    forged = sign_envelope(json.dumps(record).encode(), approvals.PAYLOAD_TYPE, load_private_key(other))
    path.write_text(json.dumps(forged), encoding="utf-8")
    result = go(work)
    assert result.code == EXIT_USAGE and "does not verify" in "\n".join(result.lines)
    assert verified_ledger(work["run"]).latest("static").approval is None


def test_changing_the_approvers_makes_every_approval_stale(work, go, approve, edit, tmp_path):
    go(work)
    approve(work)
    go(work)
    _, second = keygen(tmp_path / "second")
    (work["src"] / "keys/second.pub").write_bytes(second.read_bytes())
    edit(work["pipeline"], "    public_key: keys/example-approver.pub",
         "    public_key: keys/example-approver.pub\n  - name: Second Approver\n    public_key: keys/second.pub")
    result = go(work)
    assert result.code == EXIT_WAITING
    ledger = verified_ledger(work["run"])
    assert ledger.stages["static"][0].status == "stale" and ledger.stages["static"][0].approval is not None


def test_replacing_an_approver_key_file_makes_the_approval_stale(work, go, approve, tmp_path):
    go(work)
    approve(work)
    go(work)
    _, other = keygen(tmp_path / "replaced")
    (work["src"] / "keys/example-approver.pub").write_bytes(other.read_bytes())
    assert go(work).code == EXIT_WAITING
    assert verified_ledger(work["run"]).stages["static"][0].status == "stale"


def test_agent_approval_is_refused_before_behaviour_has_run(work, go, approve, capsys):
    go(work)
    assert approve(work, stage="agent") == EXIT_USAGE
    assert "the behaviour stage has not run" in capsys.readouterr().err


def test_approver_key_inside_a_repository_is_refused(work, go, approve, tmp_path, capsys):
    go(work)
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    key = repo / "approver.key"
    key.write_bytes(work["approver_key"].read_bytes())
    assert approve(work, key=key) == EXIT_USAGE
    assert "inside the repository" in capsys.readouterr().err


def test_approve_needs_the_pipeline_the_run_used(work, go, approve, edit, capsys):
    go(work)
    edit(work["pipeline"], "description: The reference agent", "description: A changed reference agent")
    assert approve(work) == EXIT_USAGE
    assert "has changed since the last run" in capsys.readouterr().err
    (work["run"] / approvals.POINTER_FILE).unlink()
    assert approve(work) == EXIT_USAGE
    assert "give --pipeline" in capsys.readouterr().err


def test_status_shows_pending_approval_actions_minutes_and_the_identity_caveat(work, go, approve, capsys):
    go(work)
    approve(work, minutes=20)
    capsys.readouterr()
    assert main(["status", str(work["run"])]) == 0
    out = capsys.readouterr().out
    assert "pending approvals:" in out and "approval by Example Approver" in out
    go(work)
    capsys.readouterr()
    assert main(["status", str(work["run"])]) == 0
    out = capsys.readouterr().out
    assert "approve static revision 1 by Example Approver" in out and "20 min" in out
    assert "hands-on minutes reported: 20 of the 30-minute target (within" in out
    assert "not who held the key" in out
    assert "pending approvals:" not in out


def test_a_validly_signed_but_malformed_record_stops_the_run_with_exit_2(work, go, approve):
    from agent_factory import load_private_key

    go(work)
    assert approve(work) == 0
    path = work["run"] / "approvals" / "static-r1.json"
    record = json.loads(base64.b64decode(json.loads(path.read_text(encoding="utf-8"))["payload"]))
    record["minutes"] = -5  # invalid, but signed with the listed key
    signed = sign_envelope(json.dumps(record).encode(), approvals.PAYLOAD_TYPE, load_private_key(work["approver_key"]))
    path.write_text(json.dumps(signed), encoding="utf-8")
    result = go(work)
    assert result.code == EXIT_USAGE
    assert "is signed but is not a valid approval record" in "\n".join(result.lines)
