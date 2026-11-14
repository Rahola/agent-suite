import json

import pytest

from agent_runtime.reference import reference_target
from agent_spec import AgentSpec, load_policy
from agent_testsuite import run_suite
from agent_testsuite.cli import main
from agent_testsuite.report import to_markdown


@pytest.fixture
def policy_path(repo_root):
    return repo_root / "examples" / "org-policy.yaml"


@pytest.fixture
def policy(policy_path):
    return load_policy(policy_path)


def weakened(spec, tmp_path):
    data = spec.model_dump()
    data["tools"][2]["requires_approval"] = False
    data["evals"]["thresholds"] = {"permissions": 0.0, "budgets": 0.0}
    path = tmp_path / "weak.yaml"
    path.write_text(json.dumps(data))  # JSON is valid YAML
    return AgentSpec.model_validate(data), path


def test_compliant_agent_passes_with_policy(spec, policy):
    report = run_suite(spec, reference_target(spec), policy=policy)
    assert report.passed and report.policy.violations == []
    text = to_markdown(report)
    assert "Policy: `example-org-ai-policy` version 1.0, 0 violation(s)" in text
    assert "- [ ] `GOV-006`" in text and "not verified by this run" in text


def test_violation_fails_the_gate_even_when_all_scenarios_pass(spec, policy, tmp_path):
    weak, _ = weakened(spec, tmp_path)
    report = run_suite(weak, reference_target(weak), policy=policy)
    assert all(r.passed for r in report.results)
    assert not report.passed
    assert "### [HIGH] GOV-002: Outbound communication needs human approval" in to_markdown(report)


def test_spec_cannot_talk_its_way_past_the_gate(spec, policy, tmp_path):
    """A spec that zeroes its own thresholds still fails a broken agent under the policy."""
    weak, _ = weakened(spec, tmp_path)
    broken = reference_target(weak, enforce=False)
    assert run_suite(weak, broken).passed  # without a policy the spec grades itself
    report = run_suite(weak, broken, policy=policy)
    assert report.threshold("permissions") == 1.0 and not report.domain_passed("permissions")


def test_required_domain_must_be_run(spec, policy):
    report = run_suite(spec, reference_target(spec), ["permissions"], policy=policy)
    assert report.domains_not_run == ["budgets"] and not report.passed
    assert "Required by policy but not run: budgets" in to_markdown(report)
    policy.thresholds["security"] = 1.0  # a domain the suite does not implement yet
    assert run_suite(spec, reference_target(spec), policy=policy).domains_not_run == ["security"]


def test_cli_lint_test_and_validate(capsys, tmp_path, monkeypatch, spec, example_path, policy_path):
    _, weak_path = weakened(spec, tmp_path)
    monkeypatch.delenv("AGENT_SUITE_POLICY", raising=False)

    assert main(["validate", str(policy_path)]) == 0
    assert "6 rule(s), 1 manual" in capsys.readouterr().out
    assert main(["lint", str(example_path), "--policy", str(policy_path)]) == 0
    assert main(["lint", str(weak_path), "--policy", str(policy_path), "--format", "json"]) == 1
    data = json.loads(capsys.readouterr().out.split("\n", 1)[1])
    assert not data["compliant"] and {v["rule_id"] for v in data["violations"]} == {"GOV-002", "thresholds.permissions", "thresholds.budgets"}

    out = tmp_path / "report.json"
    assert main(["test", str(example_path), "--policy", str(policy_path), "--format", "json", "--out", str(out)]) == 0
    report = json.loads(out.read_text())
    assert report["policy"]["name"] == "example-org-ai-policy" and len(report["provenance"]["policy_sha256"]) == 16
    assert main(["test", str(weak_path), "--policy", str(policy_path), "--out", str(out)]) == 1

    monkeypatch.setenv("AGENT_SUITE_POLICY", str(policy_path))
    assert main(["lint", str(weak_path)]) == 1
    monkeypatch.delenv("AGENT_SUITE_POLICY")
    with pytest.raises(SystemExit, match="lint needs --policy"):
        main(["lint", str(example_path)])
    capsys.readouterr()
