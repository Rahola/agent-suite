"""The rendered farm (``farm.json``) and the routes an edge publishes (ADR 0020, S2).

``farm.json`` is what the farm check and the studio read about a rendered farm. Only the parts
readers rely on are modelled; the rest is kept as it is. ``Route`` is what the farm asks an edge
(Cloudflare today) to publish: a hostname label, the service inside the farm, and whether sign-in
is required.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .formats import FARM_FORMAT

LABEL = r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$"
NAME = r"^[a-z0-9][a-z0-9-]*$"


class Route(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    label: str = Field(pattern=LABEL)  # one DNS label under the farm's domain
    service: str = Field(pattern=r"^https?://[a-z0-9][a-z0-9.-]*(:[0-9]{1,5})?(/.*)?$")  # inside the farm's network
    sign_in: bool = True  # an edge must not publish a route without sign-in unless this says so


class FarmAgent(BaseModel):
    model_config = ConfigDict(extra="allow")

    name: str = Field(pattern=NAME)
    hostname: str = ""
    port: int = Field(ge=1, le=65535)
    token_env: str = Field(pattern=r"^[A-Z][A-Z0-9_]*$")
    model: str = ""
    image: str = ""


class RenderedFarm(BaseModel):
    model_config = ConfigDict(extra="allow")

    format: Literal[FARM_FORMAT]
    name: str = Field(pattern=NAME)
    domain: str = ""
    agents: list[FarmAgent] = []


def read_farm(path: str | Path) -> RenderedFarm:
    """``farm.json`` (or a directory holding one), checked. Raises ValueError if it is not a rendered farm of this format."""
    path = Path(path)
    path = path / "farm.json" if path.is_dir() else path
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"{path} is not a rendered farm: {exc}") from exc
    if not isinstance(data, dict) or data.get("format") != FARM_FORMAT:
        raise ValueError(f"{path} is not a farm description of format {FARM_FORMAT} "
                         f"(it says {data.get('format') if isinstance(data, dict) else None!r}); render the farm again")
    try:
        return RenderedFarm.model_validate(data)
    except ValidationError as exc:
        raise ValueError(f"{path}: {exc}") from exc


def farm_json_schema() -> dict:
    schema = RenderedFarm.model_json_schema()
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    schema["title"] = "Rendered farm v0.1"
    return schema


def label_ok(label: str) -> bool:
    return re.match(LABEL, label) is not None
