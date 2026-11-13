import json

import pytest
from pydantic import ValidationError

from agent_suite.spec import AgentSpec, json_schema

from .conftest import ROOT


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


def test_published_schema_in_sync():
    published = json.loads((ROOT / "spec" / "agent-spec.schema.json").read_text())
    assert published == json_schema(), "run: agent-suite schema > spec/agent-spec.schema.json"
