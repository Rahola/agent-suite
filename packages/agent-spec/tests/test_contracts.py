"""ADR 0020, S2: the file contracts that several packages read live in agent-spec, once."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from agent_spec import (
    FARM_FORMAT, FORMATS, Deployment, Route, approver_env, deployment_from_dict, deployment_json_schema,
    farm_json_schema, needs_approver, read_farm, token_env, RECORDS, record_json_schema,
)

ROOT = Path(__file__).resolve().parents[3]


@pytest.mark.parametrize("name, schema", [("farm", farm_json_schema), ("deployment", deployment_json_schema)])
def test_committed_schemas_are_current(name, schema):
    path = ROOT / "packages" / "agent-spec" / f"{name}.schema.json"
    assert json.loads(path.read_text()) == schema(), f"regenerate with: agent-suite schema --kind {name} > {path.relative_to(ROOT)}"


@pytest.mark.parametrize("kind", sorted(RECORDS))
def test_committed_record_schemas_are_current(kind):
    path = ROOT / "packages" / "agent-spec" / f"{kind}.schema.json"
    assert json.loads(path.read_text()) == record_json_schema(kind), f"regenerate with: agent-suite schema --kind {kind} > {path.relative_to(ROOT)}"


def test_every_format_string_is_defined_once():
    """No module outside agent_spec/formats.py spells a format; a new version is a new constant there."""
    pattern = re.compile(r"[\"']agent-suite/[a-z-]+-v[0-9]+\.[0-9]+[\"']")
    found = []
    paths = [p for folder in ("packages", "tools", "examples") for p in (ROOT / folder).rglob("*.py")]
    for path in paths:
        if "tests" in path.parts or path.name == "formats.py" or "__pycache__" in path.parts:
            continue
        found += [f"{path.relative_to(ROOT)}: {m.group(0)}" for m in pattern.finditer(path.read_text(encoding="utf-8"))]
    assert not found, "define formats in agent_spec/formats.py only:\n" + "\n".join(found)
    assert len(set(FORMATS.values())) == len(FORMATS)


def test_token_names():
    assert token_env("handbook-assistant") == "AGENT_TOKEN_HANDBOOK_ASSISTANT"
    assert approver_env("handbook-assistant") == "AGENT_APPROVER_TOKEN_HANDBOOK_ASSISTANT"


def test_a_deployment_record_round_trips():
    from dataclasses import asdict

    d = Deployment(name="a", version="1", image="a:1", bundle_digest="sha256:x", spec_sha256="y", policy=None,
                   target="compose", model="m:x", card={"tools": [{"name": "send_email", "requires_approval": True}]})
    assert deployment_from_dict(asdict(d)) == d and needs_approver(d)
    with pytest.raises(ValueError, match="not a deployment record"):
        deployment_from_dict({"name": "a"})


def test_a_farm_of_another_format_is_refused(tmp_path):
    (tmp_path / "farm.json").write_text(json.dumps({"format": "agent-suite/farm-v9", "name": "home", "agents": []}))
    with pytest.raises(ValueError, match="not a farm description of format"):
        read_farm(tmp_path)
    (tmp_path / "farm.json").write_text(json.dumps({"format": FARM_FORMAT, "name": "home",
                                                    "agents": [{"name": "a", "port": 8101, "token_env": "AGENT_TOKEN_A"}]}))
    assert read_farm(tmp_path).agents[0].port == 8101


@pytest.mark.parametrize("label, service", [("Bad_Label", "http://x:8080"), ("ok", "file:///etc/passwd"), ("-x", "http://x")])
def test_a_route_is_checked(label, service):
    with pytest.raises(ValueError):
        Route(label=label, service=service)
