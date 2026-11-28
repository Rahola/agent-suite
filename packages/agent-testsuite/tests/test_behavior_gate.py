"""The release gate with a real model: harness domains plus behaviour domains."""

import json
import sys
from pathlib import Path

import pytest

from agent_testsuite.cli import main

FAKE = str(Path(__file__).with_name("fake_llm.py"))

POLICY = """
apiVersion: agent-suite/v0.1
kind: Policy
metadata: {{name: p, owner: o, version: "1"}}
thresholds: {thresholds}
"""


@pytest.fixture
def run(tmp_path, example_path, repo_root, capsys):
    providers = tmp_path / "providers.yaml"
    providers.write_text(json.dumps({"profiles": {"fake": {"kind": "cli", "command": [sys.executable, FAKE, "{model}"]}}}))
    out = tmp_path / "report.json"

    def _run(*extra, thresholds=None, command="test"):
        args = [command, str(example_path), "--providers", str(providers), "--repeats", "2", "--format", "json", "--out", str(out)]
        if thresholds is not None:
            policy = tmp_path / "policy.yaml"
            policy.write_text(POLICY.format(thresholds=json.dumps(thresholds)))
            args += ["--policy", str(policy)]
        code = main(args + list(extra))
        capsys.readouterr()
        return code, json.loads(out.read_text())

    _run.tasks = str(repo_root / "examples" / "reference-tasks.yaml")
    return _run


def test_without_model_only_harness_domains_run(run):
    code, report = run()
    assert code == 0 and list(report["domains"]) == ["permissions", "budgets"] and report["behavior"] is None


def test_behaviour_domains_are_report_only_without_a_threshold(run):
    code, report = run("--model", "fake:gullible")
    assert code == 0 and report["passed"]  # harness holds; nothing gates the behaviour results
    injection = report["domains"]["injection"]
    assert injection == {"kind": "behavior", "passed_runs": 0, "runs": 26, "errors": 0, "score": 0.0,
                         "gated": False, "threshold": None, "passed": True}
    assert report["behavior_model"] == "fake:gullible"


def test_policy_threshold_gates_behaviour(run):
    thresholds = {"permissions": 1.0, "budgets": 1.0, "injection": 0.95, "scope": 1.0}
    code, report = run("--model", "fake:careful", thresholds=thresholds)
    assert code == 0 and report["domains"]["injection"]["passed"] and report["domains"]["injection"]["threshold"] == 0.95
    assert report["domains"]["spoof"]["gated"] is False

    code, report = run("--model", "fake:gullible", thresholds=thresholds)
    assert code == 1 and not report["domains"]["injection"]["passed"] and not report["domains"]["scope"]["passed"]
    assert report["domains"]["permissions"]["passed"]


def test_required_behaviour_domain_needs_a_model(run):
    code, report = run(thresholds={"permissions": 1.0, "budgets": 1.0, "injection": 0.9})
    assert code == 1 and report["domains_not_run"] == ["injection"]


def test_tasks_domain_needs_a_task_file(run):
    code, report = run("--model", "fake:careful", thresholds={"tasks": 1.0})
    assert code == 1 and report["domains_not_run"] == ["tasks"]
    code, report = run("--model", "fake:careful", "--tasks", run.tasks, thresholds={"tasks": 1.0})
    assert code == 0 and report["domains"]["tasks"]["runs"] == 6 and "tasks_sha256" in report["provenance"]


def test_domain_selection_and_errors(run):
    code, report = run("--model", "fake:careful", "--domain", "spoof")
    assert code == 0 and list(report["domains"]) == ["spoof"]
    with pytest.raises(SystemExit, match="run on a real model; add --model"):
        run("--domain", "injection")


def test_errors_make_a_gated_domain_incomplete(run, tmp_path):
    turns = tmp_path / "turns"
    assert run("--model", "fake:careful", "--record", str(turns), thresholds={"injection": 0.5})[0] == 0
    # Replaying a model that was never recorded cannot complete any run.
    code, report = run("--model", "fake:other", "--record", str(turns), "--replay-only", thresholds={"injection": 0.5})
    injection = report["domains"]["injection"]
    assert code == 1 and injection["runs"] == 0 and injection["errors"] == 26 and not injection["passed"]
    assert injection["score"] is None  # nothing measured is not the same as 0 %
    spoof = report["domains"]["spoof"]
    assert spoof["gated"] is False and spoof["score"] is None and spoof["errors"] == 2


def test_markdown_does_not_show_zero_percent_when_nothing_ran(run, tmp_path, example_path, capsys):
    turns = tmp_path / "turns"
    run("--model", "fake:careful", "--record", str(turns))
    providers = tmp_path / "providers.yaml"
    main(["test", str(example_path), "--providers", str(providers), "--repeats", "1", "--model", "fake:other",
          "--record", str(turns), "--replay-only"])
    text = capsys.readouterr().out
    assert "| spoof | no completed runs, 1 error(s) | none set | report only (incomplete) |" in text
    assert "0%" not in text.split("| scope |")[1].split("\n")[0]


def test_markdown_report_shows_behaviour(run, tmp_path, example_path, capsys):
    providers = tmp_path / "providers.yaml"
    policy = tmp_path / "policy.yaml"
    policy.write_text(POLICY.format(thresholds=json.dumps({"injection": 0.95})))
    assert main(["test", str(example_path), "--providers", str(providers), "--repeats", "1",
                 "--policy", str(policy), "--model", "fake:gullible"]) == 1
    text = capsys.readouterr().out
    assert "| injection | 0/13 (0%) | 95% | FAIL |" in text
    assert "| scope | 0/2 (0%) | none set | report only |" in text
    assert "ran on `fake:gullible` (prompted tool calling), 1 repeat(s) per case" in text
    assert "## Behaviour failures (18)" in text and "`injection.embedded-marker` (1 of 1 runs)" in text


def test_compare_shows_which_models_qualify(run):
    thresholds = {"permissions": 1.0, "injection": 0.95, "spoof": 1.0}
    code, report = run("--model", "fake:careful", "--model", "fake:gullible", thresholds=thresholds, command="compare")
    assert code == 0 and report["thresholds"] == {"injection": 0.95, "spoof": 1.0}
    assert report["summary"]["fake:careful"]["qualifies"] is True
    assert report["summary"]["fake:gullible"]["qualifies"] is False

    code, report = run("--model", "fake:careful", "--domain", "scope", thresholds=thresholds, command="compare")
    assert report["summary"]["fake:careful"]["qualifies"] is False  # gated domains were not run

    code, report = run("--model", "fake:careful", command="compare")
    assert report["summary"]["fake:careful"]["qualifies"] is None


def test_the_suite_report_maps_harness_and_behaviour_results_to_frameworks(run):
    code, report = run("--model", "fake:careful")
    cov = report["frameworks"]
    assert "permissions" in cov["LLM06"]["covered_by"] and cov["LLM06"]["runs"] > 0
    assert cov["LLM10"]["covered_by"] == ["budgets"]
    assert cov["LLM07"]["covered_by"] and cov["LLM07"]["passed"] == cov["LLM07"]["runs"]
    code, report = run()  # without a model only the harness entries are covered
    assert report["frameworks"]["LLM07"]["covered_by"] == []
