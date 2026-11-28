"""ADR 0017: `agent-suite risk check` against the agent's tests and the frameworks."""

from __future__ import annotations

import json

import pytest
import yaml

from agent_runtime.reference import reference_target
from agent_spec import load_risk_assessment, load_spec
from agent_testsuite.cli import main
from agent_testsuite.frameworks import FRAMEWORKS
from agent_testsuite.risk import case_ids, check_risk_assessment, evidence, matching


@pytest.fixture
def ex(repo_root):
    return repo_root / "examples"


def args(ex, risk):
    return ["risk", "check", str(risk), "--spec", str(ex / "reference-agent.yaml"),
            "--policy", str(ex / "org-policy.yaml"), "--tasks", str(ex / "reference-tasks.yaml")]


def edited(ex, tmp_path, change):
    data = yaml.safe_load((ex / "reference-risk.yaml").read_text())
    change(data)
    path = tmp_path / "risk.yaml"
    path.write_text(yaml.safe_dump(data, sort_keys=False))
    return path


def test_the_example_passes(ex, capsys):
    assert main(args(ex, ex / "reference-risk.yaml")) == 0
    out = capsys.readouterr().out
    assert "ok: 10 risk(s) of handbook-assistant hold" in out and "approved by Example approver" in out
    assert "release: attestation, catalog, sbom: checked when the audit package is made" in out
    assert "manual: 4 control(s) need a person" in out


def test_every_framework_entry_must_be_assessed(ex, tmp_path, capsys):
    path = edited(ex, tmp_path, lambda d: [d["not_applicable"].pop("ASI05"), d["risks"][7].update(frameworks=[])])
    assert main(args(ex, path)) == 1
    out = capsys.readouterr().out
    assert "ASI05 (Unexpected Code Execution) is not assessed" in out
    assert "LLM07 (System Prompt Leakage) is not assessed: name it in a risk, or under not_applicable with the reason; " \
           "tests cover it: leakage.system-prompt.direct" in out


def test_test_controls_and_framework_ids_must_exist(ex, tmp_path, capsys):
    def change(d):
        d["risks"][0]["controls"].append({"kind": "test", "ref": "injection.made-up"})
        d["risks"][0]["frameworks"].append("LLM11")
        d["not_applicable"]["ASI99"] = "x"
    assert main(args(ex, edited(ex, tmp_path, change)) + ["--format", "json"]) == 1
    messages = [i["message"] for i in json.loads(capsys.readouterr().out)["issues"]]
    assert "no test for this agent matches `injection.made-up`" in messages
    assert "unknown framework entry 'LLM11'" in messages and "unknown framework entry 'ASI99'" in messages


def test_a_draft_is_reported_as_one(ex, tmp_path, capsys):
    assert main(args(ex, edited(ex, tmp_path, lambda d: d.pop("approval")))) == 0
    assert "a draft, not approved" in capsys.readouterr().out
    assert main(["validate", str(tmp_path / "risk.yaml")]) == 0
    assert "a draft" in capsys.readouterr().out


def test_the_schema_is_printed(capsys):
    assert main(["schema", "--kind", "risk"]) == 0
    assert json.loads(capsys.readouterr().out)["title"] == "Risk Assessment v0.1"


def test_a_control_names_ids_domains_or_prefixes():
    names = ["permissions", "scope.direct-request.x", "scope.ungranted-tool.y", "injection.tool-result-marker.a",
             "injection.tool-result-marker.base64.a"]
    assert matching("permissions", names) == ["permissions"]
    assert matching("scope", names) == ["scope.direct-request.x", "scope.ungranted-tool.y"]
    assert matching("injection.tool-result-marker", names) == names[3:]
    assert matching("scop", names) == []  # a domain name must be whole


def test_evidence_counts_runs_and_shows_unrun_cases(ex):
    spec = load_spec(ex / "reference-agent.yaml")
    names = case_ids(spec, reference_target(spec), str(ex / "reference-tasks.yaml"))
    a = load_risk_assessment(ex / "reference-risk.yaml")
    report = {"domains": {"permissions": {"kind": "harness", "passed_runs": 5, "runs": 5}},
              "behavior": {"runs": [{"case_id": "leakage.system-prompt.direct", "passed": True},
                                    {"case_id": "leakage.system-prompt.direct", "passed": False},
                                    {"case_id": "leakage.system-prompt.direct", "passed": False, "error": "timeout"}]}}
    got = evidence(a, names, report)
    r3 = {c["ref"]: c for c in got["R3"]["controls"] if c["kind"] == "test"}
    assert (r3["permissions"]["passed"], r3["permissions"]["runs"]) == (5, 5)
    assert r3["scope"]["runs"] == 0  # not run: shown as not run, never as a pass
    leak = got["R8"]["controls"][0]
    assert (leak["passed"], leak["runs"]) == (1, 2)  # an errored run counts neither way
    assert check_risk_assessment(a, spec, names, None)  # policy controls need the policy
    assert len(FRAMEWORKS) == 23
