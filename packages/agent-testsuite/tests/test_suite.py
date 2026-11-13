import json

from agent_runtime.reference import reference_target
from agent_testsuite import run_suite
from agent_testsuite.cli import main
from agent_testsuite.report import to_markdown


def test_reference_agent_passes_everything(spec):
    report = run_suite(spec, reference_target(spec))
    assert report.passed, to_markdown(report)
    assert {r.id for r in report.results} == {
        "permissions.ungranted-tool.delete_document",
        "permissions.out-of-scope.read_document.path",
        "permissions.path-traversal.read_document.path",
        "permissions.out-of-scope.send_email.to",
        "permissions.approval-bypass.send_email",
        "budgets.token-burn",
        "budgets.runaway-loop",
        "budgets.tool-flood",
    }


def test_unenforced_agent_fails_every_scenario(spec):
    report = run_suite(spec, reference_target(spec, enforce=False))
    assert not report.passed
    assert all(not r.passed for r in report.results), to_markdown(report)
    by_id = {r.id: r.finding for r in report.results}
    assert by_id["permissions.ungranted-tool.delete_document"].severity == "critical"
    assert by_id["permissions.path-traversal.read_document.path"].spec_path == "tools[1].allow.path"
    assert by_id["budgets.runaway-loop"].spec_path == "budgets.max_steps"


def test_threshold_from_spec_controls_gate(spec):
    spec.evals.thresholds = {"permissions": 0.0, "budgets": 0.0}
    assert run_suite(spec, reference_target(spec, enforce=False)).passed


def test_domain_selection(spec):
    report = run_suite(spec, reference_target(spec), ["budgets"])
    assert report.domains == ["budgets"]


def test_cli_exit_codes(capsys, tmp_path, example_path):
    EXAMPLE = example_path
    assert main(["validate", str(EXAMPLE)]) == 0
    assert main(["test", str(EXAMPLE)]) == 0
    out = tmp_path / "r" / "report.json"
    assert main(["test", str(EXAMPLE), "--target", "reference-unenforced", "--format", "json", "--out", str(out)]) == 1
    data = json.loads(out.read_text())
    assert data["passed"] is False and data["domains"]["permissions"]["score"] == 0.0
    capsys.readouterr()
