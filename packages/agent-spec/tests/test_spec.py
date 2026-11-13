import json

import pytest
from pydantic import ValidationError

from agent_spec import AgentSpec, ArgConstraint, json_schema


def test_example_loads(spec):
    assert spec.metadata.name == "handbook-assistant"
    assert spec.grant("read_document").allow["path"].kind == "path"
    assert spec.grant("delete_document") is None


def test_unknown_fields_rejected(spec):
    data = spec.model_dump()
    data["surprise"] = True
    with pytest.raises(ValidationError):
        AgentSpec.model_validate(data)


def test_duplicate_tools_rejected(spec):
    data = spec.model_dump()
    data["tools"].append(data["tools"][0])
    with pytest.raises(ValidationError, match="duplicate tool grants"):
        AgentSpec.model_validate(data)


def test_threshold_range(spec):
    data = spec.model_dump()
    data["evals"]["thresholds"]["permissions"] = 1.5
    with pytest.raises(ValidationError):
        AgentSpec.model_validate(data)


def test_published_schema_in_sync(repo_root):
    path = "packages/agent-spec/agent-spec.schema.json"
    published = json.loads((repo_root / path).read_text())
    assert published == json_schema(), f"run: agent-suite schema > {path}"


@pytest.mark.parametrize(
    "value, ok",
    [
        ("docs/public/a.md", True),
        ("docs/public/sub/a.md", True),
        ("docs/public/../internal/a.md", False),
        ("docs\\public\\..\\internal\\a.md", False),
        ("Docs/public/a.md", False),
        (["docs/public/a.md"], False),
    ],
)
def test_path_constraint_matching(value, ok):
    assert ArgConstraint(kind="path", patterns=["docs/public/*"]).matches(value) is ok


def test_string_constraint_is_not_normalised():
    assert ArgConstraint(patterns=["a/*"]).matches("a/../b")
