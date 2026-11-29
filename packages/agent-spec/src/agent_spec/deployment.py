"""The deployment record (``deployment.json``) and the names a deployment's secrets go by (ADR 0020, S2).

Written by the factory's deploy targets and the farm, read by the registry, the smoke test, the
farm check and the studio. Platform-neutral: what is specific to a target sits in ``platform``.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

APPROVALS_MOUNT = "/approvals"  # where an agent keeps held calls and their audit log (ADR 0018); owned by uid 10001


@dataclass
class Deployment:
    """Everything a target needs, with nothing platform-specific in it."""

    name: str
    version: str
    image: str
    bundle_digest: str
    spec_sha256: str
    policy: str | None
    target: str
    model: str
    port: int = 8080
    bind: str = "127.0.0.1"  # which host address the port is published on
    require_token: bool = True
    pass_env: list[str] = field(default_factory=list)  # credentials, passed by name only
    memory: str = "512m"
    cpus: str = "1.0"
    principal: str = ""
    platform: dict[str, Any] = field(default_factory=dict)  # target-specific settings
    card: dict[str, Any] = field(default_factory=dict)  # what the agent is and how it was tested; feeds the registry
    attestation: dict[str, Any] | None = None  # set when deployment required a signed attestation


def needs_approver(d: Deployment) -> bool:
    """The agent has a tool that requires approval, so its calls are held for a person (ADR 0018)."""
    return any(t.get("requires_approval") for t in d.card.get("tools", []))


def load_deployment(path: str | Path) -> Deployment:
    """A deployment record from ``deployment.json`` (or a directory holding one). Raises ValueError if it is not one."""
    path = Path(path)
    path = path / "deployment.json" if path.is_dir() else path
    try:
        return deployment_from_dict(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read the deployment {path}: {exc}") from exc


def deployment_from_dict(data: dict[str, Any]) -> Deployment:
    from pydantic import TypeAdapter, ValidationError

    try:
        return TypeAdapter(Deployment).validate_python(data)
    except ValidationError as exc:
        raise ValueError(f"not a deployment record: {exc}") from exc


def deployment_json_schema() -> dict:
    from pydantic import TypeAdapter

    schema = TypeAdapter(Deployment).json_schema()
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    schema["title"] = "Deployment record v0.1"
    return schema


def _upper(agent: str) -> str:
    return agent.upper().replace("-", "_")


def token_env(agent: str) -> str:
    """The variable a farm's ``.env`` holds an agent's caller token in (the agent itself reads AGENT_TOKEN)."""
    return "AGENT_TOKEN_" + _upper(agent)


def approver_env(agent: str) -> str:
    """The variable a farm's ``.env`` holds an agent's approver token in (the agent itself reads AGENT_APPROVER_TOKEN)."""
    return "AGENT_APPROVER_TOKEN_" + _upper(agent)
