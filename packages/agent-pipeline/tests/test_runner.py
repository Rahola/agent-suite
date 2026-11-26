"""Issue #24: the runner skeleton and stage 4 (static checks) writing the signed ledger.

No network and no model: only the static stage runs.
"""

from __future__ import annotations

import json

from agent_factory.attest import keygen
from agent_pipeline.cli import main
from agent_pipeline.runner import EXIT_FAILED, EXIT_USAGE, EXIT_WAITING, run
from agent_pipeline.signing import SIGNATURE_FILE, verified_ledger
from agent_spec.ledger import LEDGER_FILE


def test_example_pipeline_waits_for_spec_approval_with_a_signed_ledger(work, go):
    result = go(work)
    assert result.code == EXIT_WAITING, result.lines
    ledger = verified_ledger(work["run"], public_key_path=work["pub"])
    assert ledger.status == "waiting-approval"
    rev = ledger.latest("static")
    assert (rev.revision, rev.status) == (1, "waiting-approval")
    assert [c.exit for c in rev.checks] == [0, 0, 0]
    assert {i.path for i in rev.inputs} >= {"pipeline.example.yaml", "reference-agent.yaml", "org-policy.yaml", "tool-catalog.yaml"}
    assert rev.evidence and (work["run"] / rev.evidence[0].path).is_file()
    assert ledger.latest("build") is None and ledger.latest("behaviour") is None
    assert (work["run"] / SIGNATURE_FILE).is_file()


def test_lint_failure_fails_the_stage_and_nothing_runs_after_it(work, go, edit):
    edit(work["src"] / "reference-agent.yaml", "requires_approval: true", "requires_approval: false")
    result = go(work)
    assert result.code == EXIT_FAILED, result.lines
    ledger = verified_ledger(work["run"])
    rev = ledger.latest("static")
    assert rev.status == "failed" and ledger.status == "failed"
    lint = next(c for c in rev.checks if " lint " in f" {c.command} ")
    assert lint.exit == 1 and lint.findings
    assert ledger.latest("build") is None


def test_widening_change_against_the_approved_revision_fails(work, go, edit, approve):
    assert go(work).code == EXIT_WAITING
    assert approve(work) == 0
    go(work)  # records the approval
    edit(work["src"] / "reference-agent.yaml", "max_steps: 8", "max_steps: 9")
    result = go(work)
    assert result.code == EXIT_FAILED, result.lines
    ledger = verified_ledger(work["run"])
    assert [r.status for r in ledger.stages["static"]] == ["stale", "failed"]
    diff = next(c for c in ledger.latest("static").checks if c.command.startswith("agent-suite spec diff"))
    assert diff.exit == 1 and any(f.startswith("widening") for f in diff.findings)


def test_narrowing_change_against_the_approved_revision_passes(work, go, edit, approve):
    assert go(work).code == EXIT_WAITING
    assert approve(work) == 0
    go(work)  # records the approval
    edit(work["src"] / "reference-agent.yaml", "max_steps: 8", "max_steps: 7")
    assert go(work).code == EXIT_WAITING
    assert verified_ledger(work["run"]).latest("static").revision == 2


def test_unchanged_inputs_are_not_checked_again(work, go, counting):
    calls, checks = counting()
    assert go(work, checks_fn=checks).code == EXIT_WAITING
    assert go(work, checks_fn=checks).code == EXIT_WAITING
    assert len(calls) == 1
    assert len(verified_ledger(work["run"]).stages["static"]) == 1


def test_one_byte_change_makes_the_stage_stale_and_runs_a_new_revision(work, go, counting):
    calls, checks = counting()
    assert go(work, checks_fn=checks).code == EXIT_WAITING
    spec = work["src"] / "reference-agent.yaml"
    spec.write_bytes(spec.read_bytes() + b"\n")
    result = go(work, checks_fn=checks)
    assert result.code == EXIT_WAITING
    assert any("stale" in line for line in result.lines)
    assert len(calls) == 2
    assert [r.status for r in verified_ledger(work["run"]).stages["static"]] == ["stale", "waiting-approval"]


def test_failed_stage_is_not_rerun_until_an_input_changes(work, go, edit, counting):
    edit(work["src"] / "reference-agent.yaml", "requires_approval: true", "requires_approval: false")
    calls, checks = counting()
    assert go(work, checks_fn=checks).code == EXIT_FAILED
    assert go(work, checks_fn=checks).code == EXIT_FAILED
    assert len(calls) == 1


def test_tampered_ledger_is_refused_naming_the_signature(work, go):
    go(work)
    ledger_file = work["run"] / LEDGER_FILE
    ledger_file.write_text(ledger_file.read_text(encoding="utf-8").replace("waiting-approval", "approved", 1), encoding="utf-8")
    result = go(work)
    assert result.code == EXIT_USAGE
    assert "signature" in "\n".join(result.lines)
    assert main(["status", str(work["run"])]) == EXIT_USAGE


def test_missing_signature_is_refused(work, capsys, go):
    go(work)
    (work["run"] / SIGNATURE_FILE).unlink()
    result = go(work)
    assert result.code == EXIT_USAGE and "signature" in "\n".join(result.lines)
    assert main(["status", str(work["run"])]) == EXIT_USAGE
    assert "signature" in capsys.readouterr().err


def test_ledger_signed_with_another_key_is_refused(work, tmp_path, go):
    go(work)
    other, _ = keygen(tmp_path / "other")
    result = run(work["pipeline"], work["run"], other)
    assert result.code == EXIT_USAGE and "signature" in "\n".join(result.lines)


def test_key_inside_a_repository_is_refused(work, tmp_path):
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    key, _ = keygen(repo / "keys")
    result = run(work["pipeline"], work["run"], key)
    assert result.code == EXIT_USAGE
    assert "inside the repository" in "\n".join(result.lines)
    assert not (work["run"] / LEDGER_FILE).exists()


def test_missing_key_and_invalid_pipeline_are_usage_errors(work, tmp_path):
    assert run(work["pipeline"], work["run"], tmp_path / "nope.key").code == EXIT_USAGE
    bad = work["src"] / "bad.yaml"
    bad.write_text("kind: Pipeline\n", encoding="utf-8")
    assert run(bad, work["run"], work["key"]).code == EXIT_USAGE


def test_status_prints_table_and_json(work, capsys, go):
    go(work)
    assert main(["status", str(work["run"]), "--public-key", str(work["pub"])]) == 0
    out = capsys.readouterr().out
    assert "signature verified" in out and "static" in out and "waiting-approval" in out
    assert main(["status", str(work["run"]), "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["signature"]["verified"] is True
    assert data["ledger"]["stages"]["static"][0]["status"] == "waiting-approval"


def test_cli_run_exit_code(work, capsys):
    code = main(["run", str(work["pipeline"]), "--run-dir", str(work["run"]), "--signing-key", str(work["key"])])
    assert code == EXIT_WAITING
    assert "static: revision 1 waiting-approval" in capsys.readouterr().out
