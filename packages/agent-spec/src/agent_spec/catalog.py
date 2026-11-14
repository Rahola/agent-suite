"""Tool Catalog v0.1: the tools an organisation offers to agents.

The catalog is what a spec's tool grants are checked against before anything
is built: a grant must name a tool that exists, and may only constrain
arguments that tool really takes. It is also what a design agent reads to
learn which tools it can choose from.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import Field, model_validator

from .governance import Violation
from .spec import AgentSpec, _Strict


class CatalogTool(_Strict):
    name: str
    description: str = ""
    parameters: dict[str, Any] = {}  # JSON Schema of the tool input

    def arguments(self) -> list[str]:
        return list((self.parameters.get("properties") or {}).keys())


class CatalogMetadata(_Strict):
    name: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$")
    owner: str = ""
    description: str = ""


class ToolCatalog(_Strict):
    apiVersion: Literal["agent-suite/v0.1"]
    kind: Literal["ToolCatalog"]
    metadata: CatalogMetadata
    tools: list[CatalogTool] = []

    @model_validator(mode="after")
    def _unique(self) -> "ToolCatalog":
        names = [t.name for t in self.tools]
        dupes = sorted({n for n in names if names.count(n) > 1})
        if dupes:
            raise ValueError(f"duplicate tools: {', '.join(dupes)}")
        return self

    def get(self, name: str) -> CatalogTool | None:
        return next((t for t in self.tools if t.name == name), None)


def load_catalog(path: str | Path) -> ToolCatalog:
    return ToolCatalog.model_validate(yaml.safe_load(Path(path).read_text(encoding="utf-8")))


def catalog_from_tools(name: str, tools: list[Any], owner: str = "") -> ToolCatalog:
    """Build a catalog from deployed tools (anything with name, parameters and optionally description)."""
    return ToolCatalog(
        apiVersion="agent-suite/v0.1",
        kind="ToolCatalog",
        metadata=CatalogMetadata(name=name, owner=owner),
        tools=[CatalogTool(name=t.name, description=getattr(t, "description", ""), parameters=dict(t.parameters)) for t in tools],
    )


def catalog_json_schema() -> dict:
    schema = ToolCatalog.model_json_schema()
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    schema["title"] = "Tool Catalog v0.1"
    return schema


def check_catalog(spec: AgentSpec, catalog: ToolCatalog) -> list[Violation]:
    """Grants that cannot work: unknown tools, and constraints on arguments a tool does not have."""
    out: list[Violation] = []
    known = ", ".join(t.name for t in catalog.tools) or "none"
    for i, grant in enumerate(spec.tools):
        tool = catalog.get(grant.name)
        if tool is None:
            out.append(Violation(
                "CATALOG-unknown-tool", "Granted tool exists in the catalog", "high", catalog.metadata.name, f"tools[{i}]",
                f"tool `{grant.name}` is not in catalog `{catalog.metadata.name}`",
                f"Use a tool from the catalog ({known}), or have the tool added to the catalog first.",
            ))
            continue
        for arg in grant.allow:
            if arg not in tool.arguments():
                real = ", ".join(tool.arguments()) or "none"
                out.append(Violation(
                    "CATALOG-unknown-argument", "Constrained argument exists on the tool", "high", catalog.metadata.name,
                    f"tools[{i}].allow.{arg}",
                    f"tool `{grant.name}` has no argument `{arg}`; its arguments are: {real}",
                    "Constrain an argument the tool takes. A constraint on a missing argument denies every call.",
                ))
    return out
