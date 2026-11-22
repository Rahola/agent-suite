"""The run ledger v0.1 (ADR 0015): format, digests, the stale rule and safe writing."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from agent_spec import LEDGER_FILE, Approval, FileDigest, Ledger, LedgerError, ledger_json_schema, load_ledger, write_ledger
from agent_spec.ledger import (
    DomainResult,
    Event,
    add_event,
    changed_inputs,
    digest,
    finish_revision,
    new_ledger,
    path_sha256,
    record_approval,
    refresh_staleness,
    start_revision,
)

T0 = datetime(2026, 11, 23, 18, 0, tzinfo=timezone.utc)
SHA = "0" * 64


@pytest.fixture
def work(tmp_path):
    """A pipeline directory with a spec, a policy and a pipeline file, and an empty run directory."""
    pipe = tmp_path / "pipe"
    run = tmp_path / "run"
    pipe.mkdir()
    run.mkdir()
    (pipe / "pipeline.yaml").write_text("kind: Pipeline\n")
    (pipe / "agent.yaml").write_text("kind: Agent\nname: a\n")
    (pipe / "policy.yaml").write_text("kind: Policy\n")
    return {"pipeline": pipe, "run": run}


def _ledger(work) -> Ledger:
    return new_ledger("run-1", digest("pipeline.yaml", work["pipeline"]), "handbook-assistant")


def _inputs(work):
    return [digest(name, work["pipeline"]) for name in ("pipeline.yaml", "agent.yaml", "policy.yaml")]


def _approval(work, files=("agent.yaml",)) -> Approval:
    return Approval(by="Roope", keyid="k-1", signature="sig", at=T0, approved=[digest(f, work["pipeline"]) for f in files])


def _passed_run(work) -> Ledger:
    """static approved, build passed, behaviour waiting for approval."""
    ledger = _ledger(work)
    start_revision(ledger, "static", _inputs(work), now=T0)
    finish_revision(ledger, "static", "waiting-approval", now=T0)
    record_approval(ledger, "static", _approval(work))
    start_revision(ledger, "build", _inputs(work), now=T0)
    (work["run"] / "bundle").mkdir()
    (work["run"] / "bundle" / "bundle.json").write_text("{}")
    finish_revision(ledger, "build", "passed", now=T0, outputs=[digest("bundle", work["run"], base="run")])
    start_revision(ledger, "behaviour", _inputs(work), now=T0)
    finish_revision(ledger, "behaviour", "waiting-approval", now=T0, model="mistral:m", provenance="live", repeats=3)
    return ledger


# --- Format ---------------------------------------------------------------------


def test_published_schema_in_sync(repo_root):
    path = "packages/agent-spec/run-ledger.schema.json"
    published = json.loads((repo_root / path).read_text())
    assert published == ledger_json_schema(), f"run: agent-suite schema --kind run > {path}"


def test_adr_example_validates(repo_root):
    """The example ledger in ADR 0015 is valid once its abbreviated digests are filled in."""
    text = (repo_root / "docs/adr/0015-pipeline-and-run-ledger.md").read_text()
    block = text.split("## Example ledger", 1)[1].split("```json", 1)[1].split("```", 1)[0]
    filled = block.replace('"MEU…"', '"sig"').replace('"MEQ…"', '"sig"').replace('"k-4e1…"', '"k-1"')
    import re

    filled = re.sub(r'"[0-9a-f]{1,4}…"', f'"{SHA}"', filled)
    ledger = Ledger.model_validate(json.loads(filled))
    assert [r.status for r in ledger.stages["behaviour"]] == ["failed", "waiting-approval"]


def test_round_trip(work):
    ledger = _passed_run(work)
    path = write_ledger(ledger, work["run"])
    assert path == work["run"] / LEDGER_FILE
    assert load_ledger(work["run"]) == ledger


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d["stages"]["static"][0].update(status="paused"),
        lambda d: d["stages"]["static"][0]["inputs"][0].pop("sha256"),
        lambda d: d["stages"]["static"][0]["approval"].pop("by"),
        lambda d: d["stages"]["static"][0]["approval"].pop("at"),
        lambda d: d["stages"]["static"][0]["approval"].pop("keyid"),
        lambda d: d["stages"]["static"][0]["approval"].pop("signature"),
        lambda d: d["stages"]["static"][0].pop("approval"),
        lambda d: d["stages"]["build"][0].update(revision=2),
        lambda d: d.update(format="agent-suite/run-v9"),
        lambda d: d.update(unknown_field=1),
    ],
    ids=["unknown status", "input without digest", "approval without by", "approval without at",
         "approval without keyid", "approval without signature", "approved without approval",
         "revisions not numbered from 1", "wrong format", "unknown field"],
)
def test_invalid_ledgers_are_rejected(work, change):
    data = _passed_run(work).model_dump(mode="json")
    change(data)
    with pytest.raises(ValidationError):
        Ledger.model_validate(data)


@pytest.mark.parametrize("path", ["/etc/passwd", "../outside.yaml", "a/../../b", "a\\b", ""])
def test_paths_must_stay_inside_their_base(path):
    with pytest.raises(ValidationError):
        FileDigest(path=path, sha256=SHA)


def test_digest_refuses_a_file_outside_the_base(work, tmp_path):
    (tmp_path / "outside.yaml").write_text("x")
    with pytest.raises(LedgerError):
        digest(tmp_path / "outside.yaml", work["pipeline"])
    with pytest.raises(LedgerError):
        digest("../outside.yaml", work["pipeline"])


def test_signed_events_need_a_signature():
    with pytest.raises(ValidationError):
        Event(at=T0, action="approve", by="Roope")
    with pytest.raises(ValidationError):
        Event(at=T0, action="confirm-budget", by="Roope", keyid="k", signature="s")  # no limit
    Event(at=T0, action="confirm-budget", by="Roope", keyid="k", signature="s", limit_eur=5.0, provider_cap_eur=10.0)


# --- Digests ----------------------------------------------------------------------


def test_directory_digest_ignores_order_and_times(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    for d, names in ((a, ["x", "y", "sub/z"]), (b, ["sub/z", "y", "x"])):
        for name in names:
            (d / name).parent.mkdir(parents=True, exist_ok=True)
            (d / name).write_text(name)
    os.utime(b / "x", (0, 0))
    assert path_sha256(a) == path_sha256(b)
    (b / "y").write_text("changed")
    assert path_sha256(a) != path_sha256(b)


# --- The stale rule ------------------------------------------------------------------


def test_one_changed_byte_makes_that_stage_and_all_later_ones_stale(work):
    ledger = _passed_run(work)
    (work["pipeline"] / "agent.yaml").write_text("kind: Agent\nname: b\n")
    assert changed_inputs(ledger.latest("static"), work) == ["agent.yaml", "agent.yaml"]  # input and approved
    assert refresh_staleness(ledger, work) == ["static", "build", "behaviour"]
    assert all(ledger.latest(s).status == "stale" for s in ("static", "build", "behaviour"))
    assert ledger.latest("static").approval is not None  # the approval is kept as history, but no longer counts


def test_unchanged_inputs_keep_stages_valid(work):
    ledger = _passed_run(work)
    assert refresh_staleness(ledger, work) == []
    assert ledger.latest("static").status == "approved"


def test_a_changed_output_makes_its_stage_and_later_ones_stale(work):
    ledger = _passed_run(work)
    (work["run"] / "bundle" / "bundle.json").write_text('{"tampered": true}')
    assert refresh_staleness(ledger, work) == ["build", "behaviour"]
    assert ledger.latest("static").status == "approved"


def test_a_missing_input_counts_as_changed(work):
    ledger = _passed_run(work)
    (work["pipeline"] / "policy.yaml").unlink()
    assert refresh_staleness(ledger, work) == ["static", "build", "behaviour"]


def test_a_changed_pipeline_file_makes_everything_stale(work):
    ledger = _passed_run(work)
    (work["pipeline"] / "pipeline.yaml").write_text("kind: Pipeline\napprovers: []\n")
    assert refresh_staleness(ledger, work) == ["static", "build", "behaviour"]


# --- Revisions and approvals -----------------------------------------------------------


def test_a_new_revision_keeps_the_earlier_ones(work):
    ledger = _passed_run(work)
    write_ledger(ledger, work["run"])
    first = ledger.stages["behaviour"][0].model_copy(deep=True)
    refresh_staleness(ledger, work)
    (work["pipeline"] / "agent.yaml").write_text("kind: Agent\nname: c\n")
    refresh_staleness(ledger, work)
    start_revision(ledger, "behaviour", _inputs(work), now=T0)
    finish_revision(ledger, "behaviour", "failed", now=T0)
    write_ledger(ledger, work["run"])
    saved = load_ledger(work["run"])
    assert [r.revision for r in saved.stages["behaviour"]] == [1, 2]
    assert saved.stages["behaviour"][0].model_dump(exclude={"status"}) == first.model_dump(exclude={"status"})


def test_only_one_running_revision(work):
    ledger = _ledger(work)
    start_revision(ledger, "static", _inputs(work))
    with pytest.raises(LedgerError):
        start_revision(ledger, "static", _inputs(work))


def test_approval_needs_a_waiting_stage(work):
    ledger = _ledger(work)
    start_revision(ledger, "static", _inputs(work))
    finish_revision(ledger, "static", "failed")
    with pytest.raises(LedgerError, match="failed, not waiting"):
        record_approval(ledger, "static", _approval(work))
    with pytest.raises(LedgerError, match="not-run"):
        record_approval(ledger, "build", _approval(work))


def test_a_revision_cannot_finish_as_approved(work):
    ledger = _ledger(work)
    start_revision(ledger, "static", _inputs(work))
    with pytest.raises(LedgerError):
        finish_revision(ledger, "static", "approved")


# --- Writing ------------------------------------------------------------------------


def test_finished_revisions_cannot_be_edited(work):
    ledger = _passed_run(work)
    write_ledger(ledger, work["run"])
    ledger.stages["build"][0].results = {"permissions": DomainResult(passed=1, runs=1, threshold=1.0)}
    with pytest.raises(LedgerError, match="cannot be edited"):
        write_ledger(ledger, work["run"])


def test_a_finished_failure_cannot_become_a_pass(work):
    ledger = _ledger(work)
    start_revision(ledger, "static", _inputs(work))
    finish_revision(ledger, "static", "failed")
    write_ledger(ledger, work["run"])
    ledger.stages["static"][0].status = "passed"
    with pytest.raises(LedgerError, match="from 'failed' to 'passed'"):
        write_ledger(ledger, work["run"])


def test_revisions_and_events_cannot_be_removed(work):
    ledger = _passed_run(work)
    add_event(ledger, Event(at=T0, action="approve", by="Roope", keyid="k", signature="s", stage="static", revision=1))
    write_ledger(ledger, work["run"])
    trimmed = ledger.model_copy(deep=True)
    trimmed.stages["behaviour"] = []
    with pytest.raises(LedgerError, match="cannot be removed"):
        write_ledger(trimmed, work["run"])
    trimmed = ledger.model_copy(deep=True)
    trimmed.events = []
    with pytest.raises(LedgerError, match="events"):
        write_ledger(trimmed, work["run"])


def test_allowed_transitions_can_be_written(work):
    ledger = _passed_run(work)
    write_ledger(ledger, work["run"])
    record_approval(ledger, "behaviour", _approval(work))
    write_ledger(ledger, work["run"])
    (work["pipeline"] / "agent.yaml").write_text("kind: Agent\nname: d\n")
    refresh_staleness(ledger, work)
    write_ledger(ledger, work["run"])
    assert [load_ledger(work["run"]).latest(s).status for s in ("static", "build", "behaviour")] == ["stale"] * 3


def test_secret_values_are_never_written(work, monkeypatch):
    monkeypatch.setenv("MISTRAL_API_KEY", "sk-test-1234567890")
    ledger = _ledger(work)
    start_revision(ledger, "static", _inputs(work))
    finish_revision(ledger, "static", "failed", checks=[{"command": "lint", "exit": 1, "findings": ["ok"]}])
    path = write_ledger(ledger, work["run"])
    assert "sk-test-1234567890" not in path.read_text()

    ledger.stages["static"].append(ledger.stages["static"][0].model_copy(update={"revision": 2, "note": "sk-test-1234567890"}))
    with pytest.raises(LedgerError, match="credential"):
        write_ledger(ledger, work["run"])
    assert "sk-test-1234567890" not in path.read_text()


def test_an_interrupted_write_leaves_the_previous_ledger(work, monkeypatch):
    ledger = _passed_run(work)
    path = write_ledger(ledger, work["run"])
    before = path.read_text()
    record_approval(ledger, "behaviour", _approval(work))

    def broken_replace(src, dst):
        raise OSError("disk full")

    monkeypatch.setattr("agent_spec.ledger.os.replace", broken_replace)
    with pytest.raises(OSError):
        write_ledger(ledger, work["run"])
    assert path.read_text() == before
    assert load_ledger(work["run"]).latest("behaviour").status == "waiting-approval"
    assert [p.name for p in work["run"].iterdir() if p.name.startswith(".ledger-")] == []


def test_loading_reports_bad_files(work):
    with pytest.raises(LedgerError, match="no ledger"):
        load_ledger(work["run"])
    (work["run"] / LEDGER_FILE).write_text("{not json")
    with pytest.raises(LedgerError, match="not valid JSON"):
        load_ledger(work["run"])
    (work["run"] / LEDGER_FILE).write_text('{"format": "agent-suite/run-v0.1"}')
    with pytest.raises(LedgerError, match="not a valid run ledger"):
        load_ledger(work["run"])


def test_ledger_path_is_the_run_directory_or_a_json_file(work):
    ledger = _ledger(work)
    assert write_ledger(ledger, work["run"]) == work["run"] / LEDGER_FILE
    assert write_ledger(ledger, work["run"] / "other.json") == work["run"] / "other.json"
    assert write_ledger(ledger, work["run"] / "new-run") == work["run"] / "new-run" / LEDGER_FILE
    with pytest.raises(LedgerError, match="run directory or a .json"):
        write_ledger(ledger, work["run"] / "ledger.txt")
    assert not (work["run"] / "ledger.txt").exists()
