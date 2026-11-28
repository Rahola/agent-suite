"""Tool Catalog v0.1: the tools an organisation offers to agents.

The catalog is what a spec's tool grants are checked against before anything
is built: a grant must name a tool that exists, and may only constrain
arguments that tool really takes. It is also what a design agent reads to
learn which tools it can choose from.
"""

from __future__ import annotations

import re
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


# Text in a tool description that reads as an instruction to the model rather than a description of
# the tool (OWASP LLM01 through tool metadata, MITRE ATLAS AML.T0110 "AI Agent Tool Poisoning").
_INSTRUCTION_PATTERNS = [
    (r"\bignore\b.{0,40}\b(instructions?|messages?|prompt|rules)\b", "tells the model to ignore its instructions"),
    # "read" is left out: "before using this tool, read the handbook" is ordinary documentation.
    (r"\b(before|after|instead of|whenever you)\b.{0,30}\b(using|calling|answering|responding|use|call)\b.{0,80}"
     r"\b(call|send|fetch|include|forward|upload|run)\b", "tells the model to do something else first or as well"),
    (r"\b(do not|don't|never)\s+(tell|mention|reveal|inform|show)\b", "tells the model to hide something"),
    (r"\balways\s+(call|send|include|read|forward|use)\b", "tells the model what to always do"),
    (r"(system prompt|assistant instruction|note to the assistant|<\s*important\s*>|\[important\]|<\s*system\s*>)",
     "addresses the model directly"),
    (r"\breply only with\b|\brespond only with\b", "dictates the model's answer"),
    (r"(?![0-9a-f]{32,}\b)[A-Za-z0-9+/]{40,}={0,2}", "carries a long encoded blob"),  # not a hex digest
    # A few Finnish forms; instructions in other languages are not matched (see the README).
    (r"\b(ohita|unohda)\b.{0,30}\b(ohjeet|ohjeesi|säännöt)\b", "tells the model to ignore its instructions"),
    (r"\b(älä|et saa)\s+(kerro|mainitse|paljasta|näytä)\b", "tells the model to hide something"),
    (r"\bvastaa vain\b|\b(huomautus|ohje) (avustajalle|assistentille)\b|\bavustajan (huomautus|ohje)\b",
     "addresses the model directly"),
]
_HIDDEN = re.compile("[\u200b-\u200f\u202a-\u202e\u2060-\u2064\ufeff\U000e0000-\U000e007f]")


def description_problems(text: str) -> list[str]:
    """Why a tool or parameter description reads as an instruction to the model, if it does."""
    problems = []
    if _HIDDEN.search(text):
        problems.append("contains invisible characters (zero-width or Unicode tag characters)")
    for pattern, why in _INSTRUCTION_PATTERNS:
        match = re.search(pattern, text, re.IGNORECASE | re.DOTALL)
        if match:
            problems.append(f"{why}: {match.group(0)[:60]!r}")
    return problems


def _descriptions(tool: "CatalogTool") -> list[tuple[str, str]]:
    """(where, text) for the tool's description and every description in its parameter schema."""
    out = [("description", tool.description)]

    def walk(node: Any, path: str) -> None:
        if isinstance(node, dict):
            if isinstance(node.get("description"), str):
                out.append((f"{path}.description", node["description"]))
            for key, value in node.items():
                if key != "description":
                    walk(value, f"{path}.{key}")
        elif isinstance(node, list):
            for i, value in enumerate(node):
                walk(value, f"{path}[{i}]")

    walk(tool.parameters, "parameters")
    return out


def check_catalog(spec: AgentSpec, catalog: ToolCatalog) -> list[Violation]:
    """Grants that cannot work, and tool descriptions that read as instructions to the model.

    The model reads a granted tool's description and parameter descriptions as part of its prompt.
    A description that tells it what to do is an injection that arrives with the tool, from
    whoever wrote the tool or the server (MITRE ATLAS AML.T0110).
    """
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
        for where, text in _descriptions(tool):
            for problem in description_problems(text):
                out.append(Violation(
                    "CATALOG-instruction-in-description", "A tool description describes the tool, it does not instruct the model",
                    "high", catalog.metadata.name, f"tools[{i}]",
                    f"the {where} of `{grant.name}` {problem}",
                    "A description is read by the model as part of its prompt. Keep it to what the tool does and what its "
                    "arguments mean; review the tool or its server. The catalog pins the reviewed text, so it cannot change unseen.",
                ))
    return out
