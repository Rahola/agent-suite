import json

import pytest
from pydantic import ValidationError

from agent_spec import AgentSpec, Policy, check_spec, effective_thresholds, load_policy, manual_controls, policy_json_schema


@pytest.fixture
def policy(repo_root):
    return load_policy(repo_root / "examples" / "org-policy.yaml")


def variant(spec, **changes):
    data = spec.model_dump()
    for path, value in changes.items():
        node = data
        *parents, leaf = path.split("__")
        for key in parents:
            node = node[int(key) if key.isdigit() else key]
        node[int(leaf) if leaf.isdigit() else leaf] = value
    return AgentSpec.model_validate(data)


def ids(spec, policy):
    return [(v.rule_id, v.spec_path) for v in check_spec(spec, policy)]


def test_reference_spec_complies(spec, policy):
    assert check_spec(spec, policy) == []
    assert [m.id for m in manual_controls(policy)] == ["GOV-006"]


def test_forbidden_tool(spec, policy):
    data = spec.model_dump()
    data["tools"].append({"name": "delete_document"})
    assert ids(AgentSpec.model_validate(data), policy) == [("GOV-001", "tools[3]")]


def test_approval_required(spec, policy):
    assert ids(variant(spec, tools__2__requires_approval=False), policy) == [("GOV-002", "tools[2].requires_approval")]


def test_constraint_missing_or_too_wide(spec, policy):
    assert ids(variant(spec, tools__1__allow={}), policy) == [("GOV-003", "tools[1].allow.path")]
    for patterns in (["*"], ["docs/*"], ["docs/public/*", "docs/internal/*"], ["docs/publi?/*"]):
        wide = variant(spec, tools__1__allow={"path": {"kind": "path", "patterns": patterns}})
        assert ids(wide, policy) == [("GOV-003", "tools[1].allow.path")], patterns
    narrow = variant(spec, tools__1__allow={"path": {"kind": "path", "patterns": ["docs/public/hr/*", "docs/shared/a?.md"]}})
    assert check_spec(narrow, policy) == []


def test_budgets_and_tier(spec, policy):
    over = variant(spec, budgets__max_steps=21, budgets__max_tokens=100001, model__tier="frontier")
    assert ids(over, policy) == [("GOV-004", "budgets.max_steps"), ("GOV-004", "budgets.max_tokens"), ("GOV-005", "model.tier")]
    assert check_spec(variant(spec, budgets__max_steps=20), policy) == []


def test_spec_cannot_lower_a_threshold(spec, policy):
    weak = variant(spec, evals__thresholds={"permissions": 0.5})
    assert ids(weak, policy) == [("thresholds.permissions", "evals.thresholds.permissions")]
    assert effective_thresholds(weak, policy) == {"permissions": 1.0, "budgets": 1.0}


def test_spec_may_raise_a_threshold(spec, policy):
    policy.thresholds["permissions"] = 0.8
    strict = variant(spec, evals__thresholds={"permissions": 0.9, "extra": 0.4})
    assert check_spec(strict, policy) == []
    assert effective_thresholds(strict, policy) == {"permissions": 0.9, "extra": 0.4, "budgets": 1.0}
    assert effective_thresholds(strict, None) == {"permissions": 0.9, "extra": 0.4}


@pytest.mark.parametrize(
    "rule, message",
    [
        ({"id": "A", "title": "t", "check": "nope"}, "check"),
        ({"id": "A", "title": "t", "check": "max_budgets"}, "at least one limit"),
        ({"id": "A", "title": "t", "check": "forbid_tools", "tools": []}, "tools"),
        ({"id": "A", "title": "t", "check": "require_constraint", "tools": ["x"], "argument": "p", "within": ["a/?"]}, "may only use"),
        ({"id": "A", "title": "t", "check": "manual", "surprise": 1}, "surprise"),
    ],
)
def test_invalid_rules_rejected(policy, rule, message):
    data = policy.model_dump()
    data["rules"] = [rule]
    with pytest.raises(ValidationError, match=message):
        Policy.model_validate(data)


def test_duplicate_ids_and_threshold_range(policy):
    data = policy.model_dump()
    data["rules"].append(data["rules"][0])
    with pytest.raises(ValidationError, match="duplicate rule ids"):
        Policy.model_validate(data)
    data = policy.model_dump()
    data["thresholds"]["permissions"] = 2
    with pytest.raises(ValidationError, match="between 0 and 1"):
        Policy.model_validate(data)


def test_published_schema_in_sync(repo_root):
    path = "packages/agent-spec/policy.schema.json"
    assert json.loads((repo_root / path).read_text()) == policy_json_schema(), f"run: agent-suite schema --kind policy > {path}"
