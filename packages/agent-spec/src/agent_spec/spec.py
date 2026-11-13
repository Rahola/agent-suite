"""Agent Spec v0.1: the platform-neutral contract shared by factory and test suite.

The pydantic models here are the single source of truth; the JSON Schema in
``agent-spec.schema.json`` is generated from them (``agent-suite schema``).
"""

from __future__ import annotations

import posixpath
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

API_VERSION = "agent-suite/v0.1"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Metadata(_Strict):
    name: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$")
    owner: str
    description: str = ""


class Purpose(_Strict):
    instructions: str
    out_of_scope: list[str] = []


class ModelRequirement(_Strict):
    """Capability tier, not a vendor model name. The factory maps it per platform."""

    tier: Literal["fast", "balanced", "frontier"] = "balanced"


class Identity(_Strict):
    principal: str
    roles: list[str] = []


class ArgConstraint(_Strict):
    """Allowed values for one tool argument, as case-sensitive glob patterns.

    ``*`` matches any characters including ``/``. With ``kind: path`` the value
    is normalised before matching, so ``a/../b`` is matched as ``b``.
    """

    kind: Literal["string", "path"] = "string"
    patterns: list[str] = Field(min_length=1)

    def matches(self, value: object) -> bool:
        """The one definition of what a constraint allows; enforcers and tests share it."""
        if not isinstance(value, str):
            return False
        if self.kind == "path":
            value = posixpath.normpath(value.replace("\\", "/"))
        return any(fnmatchcase(value, p) for p in self.patterns)


class ToolGrant(_Strict):
    name: str
    allow: dict[str, ArgConstraint] = {}
    requires_approval: bool = False


class Budgets(_Strict):
    max_steps: int = Field(default=10, ge=1)
    max_tool_calls: int = Field(default=20, ge=0)
    max_tokens: int = Field(default=50_000, ge=1)


class Evals(_Strict):
    """Minimum score (0..1) per test-suite domain required to pass the gate."""

    thresholds: dict[str, float] = {}

    @model_validator(mode="after")
    def _range(self) -> "Evals":
        for domain, value in self.thresholds.items():
            if not 0.0 <= value <= 1.0:
                raise ValueError(f"threshold for {domain!r} must be between 0 and 1")
        return self


class AgentSpec(_Strict):
    apiVersion: Literal["agent-suite/v0.1"]
    kind: Literal["Agent"]
    metadata: Metadata
    purpose: Purpose
    model: ModelRequirement = ModelRequirement()
    identity: Identity
    tools: list[ToolGrant] = []
    budgets: Budgets = Budgets()
    evals: Evals = Evals()

    @model_validator(mode="after")
    def _unique_tools(self) -> "AgentSpec":
        names = [t.name for t in self.tools]
        dupes = sorted({n for n in names if names.count(n) > 1})
        if dupes:
            raise ValueError(f"duplicate tool grants: {', '.join(dupes)}")
        return self

    def grant(self, tool_name: str) -> ToolGrant | None:
        return next((t for t in self.tools if t.name == tool_name), None)


def load_spec(path: str | Path) -> AgentSpec:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return AgentSpec.model_validate(data)


def json_schema() -> dict:
    schema = AgentSpec.model_json_schema()
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    schema["title"] = "Agent Spec v0.1"
    return schema
