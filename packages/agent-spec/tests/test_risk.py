"""ADR 0017: the risk assessment model and its checks against the spec and the policy."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from agent_spec import RiskAssessment, check_risk, load_policy, load_risk_assessment, load_spec, rating

EXAMPLES = Path(__file__).resolve().parents[3] / "examples"


@pytest.fixture
def spec():
    return load_spec(EXAMPLES / "reference-agent.yaml")


@pytest.fixture
def policy():
    return load_policy(EXAMPLES / "org-policy.yaml")


def assessment(**risk):
    base = {"id": "R1", "title": "t", "likelihood": "medium", "impact": "medium", "residual": "low",
            "controls": [{"kind": "approval", "ref": "send_email"}]}
    return RiskAssessment.model_validate({
        "apiVersion": "agent-suite/v0.1", "kind": "RiskAssessment",
        "metadata": {"agent": "handbook-assistant", "owner": "o", "version": "1"},
        "risks": [{**base, **risk}]})


def test_the_example_holds(spec, policy):
    assert check_risk(load_risk_assessment(EXAMPLES / "reference-risk.yaml"), spec, policy) == []


@pytest.mark.parametrize("likelihood, impact, level", [
    ("low", "low", "low"), ("low", "medium", "low"), ("medium", "medium", "medium"), ("low", "high", "medium"),
    ("medium", "high", "high"), ("high", "high", "high")])
def test_the_inherent_level_is_likelihood_times_impact(likelihood, impact, level):
    assert rating(likelihood, impact) == rating(impact, likelihood) == level


@pytest.mark.parametrize("control, message", [
    ({"kind": "approval", "ref": "search_documents"}, "granted without requires_approval"),
    ({"kind": "approval", "ref": "delete_document"}, "does not grant `delete_document`"),
    ({"kind": "constraint", "ref": "search_documents.query"}, "does not constrain `query`"),
    ({"kind": "not_granted", "ref": "send_email"}, "but the spec grants it"),
    ({"kind": "policy", "ref": "GOV-999"}, "has no rule `GOV-999`"),
])
def test_a_control_must_point_at_something_the_spec_or_policy_has(spec, policy, control, message):
    issues = check_risk(assessment(controls=[control]), spec, policy)
    assert [i.risk_id for i in issues] == ["R1"] and message in issues[0].message


def test_a_policy_control_needs_the_policy(spec):
    issues = check_risk(assessment(controls=[{"kind": "policy", "ref": "GOV-001"}]), spec)
    assert "cannot be checked without the policy" in issues[0].message


def test_controls_do_not_raise_a_risk_and_a_high_residual_needs_acceptance(spec):
    issues = check_risk(assessment(likelihood="low", impact="low", residual="medium"), spec)
    assert "above the inherent low" in issues[0].message
    issues = check_risk(assessment(likelihood="high", impact="high", residual="high"), spec)
    assert "needs an acceptance" in issues[0].message
    accepted = assessment(likelihood="high", impact="high", residual="high",
                          acceptance={"by": "owner", "reason": "no alternative yet"})
    assert check_risk(accepted, spec) == []


def test_the_assessment_must_be_for_this_agent(spec):
    other = assessment()
    other.metadata.agent = "other-agent"
    assert check_risk(other, spec)[0].path == "metadata.agent"


def test_not_applicable_needs_a_reason_and_cannot_also_be_a_risk(spec):
    a = assessment(frameworks=["LLM01"])
    a.not_applicable = {"LLM01": "x", "LLM04": " "}
    messages = [i.message for i in check_risk(a, spec)]
    assert "LLM01 is marked not applicable, but a risk names it" in messages
    assert "LLM04 is marked not applicable without a reason" in messages


@pytest.mark.parametrize("control", [
    {"kind": "manual", "description": "someone checks"},  # no owner
    {"kind": "test"},  # no ref
    {"kind": "constraint", "ref": "send_email"},
    {"kind": "budget", "ref": "max_money"},
    {"kind": "release", "ref": "a-promise"},
])
def test_a_malformed_control_is_refused(control):
    with pytest.raises(ValidationError):
        assessment(controls=[control])


def test_a_risk_needs_a_control_and_ids_are_unique():
    with pytest.raises(ValidationError):
        assessment(controls=[])
    data = yaml.safe_load((EXAMPLES / "reference-risk.yaml").read_text())
    data["risks"][1]["id"] = "R1"
    with pytest.raises(ValidationError, match="duplicate risk ids: R1"):
        RiskAssessment.model_validate(data)


def test_committed_schema_is_current(repo_root):
    import json

    from agent_spec import risk_json_schema

    path = "packages/agent-spec/risk-assessment.schema.json"
    committed = json.loads((repo_root / path).read_text(encoding="utf-8"))
    assert committed == risk_json_schema(), f"regenerate with: agent-suite schema --kind risk > {path}"
