"""The pipeline file, ``kind: Pipeline`` v0.1 (ADR 0015 decision 2).

A pipeline declares what to run on (the subject), the stages of the slice in
order, the model and budget for behaviour tests, and who may approve. It does
not declare whether there are approvals: the spec is approved after ``static``
and the agent after ``behaviour``, always, and no field can change that.
Thresholds are not here either. They come only from the policy.

Two layers of checking:

- ``Pipeline`` (pydantic) checks the shape: known fields, the stage order and
  the approvers. ``pipeline.schema.json`` is generated from it.
- ``check_pipeline`` checks it against the file system: every named file
  exists and stays under the pipeline's directory, each approver key is an
  Ed25519 public key, nothing secret is written inline, and a paid model has
  a budget.

This module needs no cryptography: it recognises an Ed25519 public key by its
fixed DER prefix.
"""

from __future__ import annotations

import base64
import binascii
import os
import re
from pathlib import Path, PurePosixPath
from typing import Any, Callable, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

API_VERSION = "agent-suite/v0.1"
STAGES = ("static", "build", "behaviour")

# SubjectPublicKeyInfo for Ed25519 (RFC 8410): this 12-byte prefix, then the 32-byte key.
_ED25519_SPKI_PREFIX = bytes.fromhex("302a300506032b6570032100")

# Values that look like credentials. Paths, names and model references never match these.
_SECRET_PATTERNS = [
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{16,}"),
    re.compile(r"\bsk-ant-[A-Za-z0-9_-]{16,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}"),
    re.compile(r"\bxox[abposr]-[A-Za-z0-9-]{10,}"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"),
]
_SECRET_ENV_NAME = re.compile(r"(KEY|TOKEN|SECRET|PASSWORD|PASSPHRASE|CREDENTIAL)", re.IGNORECASE)


class PipelineError(ValueError):
    """The pipeline file is invalid. The message names the field."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _relative_path(value: str) -> str:
    if not value or "\\" in value:
        raise ValueError("must be a non-empty relative path with forward slashes")
    p = PurePosixPath(value)
    if p.is_absolute() or ".." in p.parts:
        raise ValueError(f"{value!r} must be relative to the pipeline file and stay under its directory (no '..')")
    return value


class Metadata(_Strict):
    name: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$")
    description: str | None = None


class Subject(_Strict):
    """The files the pipeline runs on. Paths are relative to the pipeline file."""

    spec: str
    policy: str
    catalog: str | None = None
    tasks: str | None = None
    tools: str | None = Field(default=None, description="Python reference 'module:function' that builds the tools")
    mcp: str | None = Field(default=None, description="MCP tool configuration file")
    sources: list[str] = Field(default=[], description="Governance source documents for `policy sources --strict`")

    @field_validator("spec", "policy", "catalog", "tasks", "mcp")
    @classmethod
    def _paths(cls, value: str | None) -> str | None:
        return None if value is None else _relative_path(value)

    @field_validator("sources")
    @classmethod
    def _source_paths(cls, value: list[str]) -> list[str]:
        return [_relative_path(v) for v in value]

    @field_validator("tools")
    @classmethod
    def _tools_ref(cls, value: str | None) -> str | None:
        if value is not None and not re.fullmatch(r"[A-Za-z_][\w.]*:[A-Za-z_]\w*", value):
            raise ValueError("must be a Python reference 'package.module:function'")
        return value

    @model_validator(mode="after")
    def _one_tool_source(self) -> "Subject":
        if self.tools and self.mcp:
            raise ValueError("give either tools or mcp, not both")
        return self


class Approver(_Strict):
    name: str = Field(min_length=1)
    public_key: str = Field(description="Path to the approver's Ed25519 public key (PEM)")

    @field_validator("public_key")
    @classmethod
    def _path(cls, value: str) -> str:
        return _relative_path(value)


class Budget(_Strict):
    limit_eur: float = Field(gt=0, description="The pipeline's limit for live model use; the provider's own cap is the outer limit")


class Behaviour(_Strict):
    model: str = Field(pattern=r"^[A-Za-z0-9_.-]+:\S+$", description="Model reference 'profile:model'")
    repeats: int = Field(default=1, ge=1, le=20)
    recordings: str | None = Field(default=None, description="Directory for recordings; the replay rule decides when they suffice")
    budget: Budget | None = None

    @field_validator("recordings")
    @classmethod
    def _path(cls, value: str | None) -> str | None:
        return None if value is None else _relative_path(value)


class BehaviourStage(_Strict):
    behaviour: Behaviour


Stage = Literal["static", "build"] | BehaviourStage


def stage_name(stage: Stage) -> str:
    return stage if isinstance(stage, str) else "behaviour"


class Pipeline(_Strict):
    apiVersion: Literal["agent-suite/v0.1"]
    kind: Literal["Pipeline"]
    metadata: Metadata
    subject: Subject
    approvers: list[Approver] = Field(min_length=1, description="Who may approve; approvals are fixed: the spec after static, the agent after behaviour")
    stages: list[Stage] = Field(min_length=1)

    @field_validator("stages", mode="before")
    @classmethod
    def _known_stages(cls, value: Any) -> Any:
        if not isinstance(value, list):
            return value
        for i, item in enumerate(value):
            name = item if isinstance(item, str) else (next(iter(item)) if isinstance(item, dict) and len(item) == 1 else None)
            if name not in STAGES:
                raise ValueError(f"stages[{i}]: unknown stage {item!r}; known stages are {', '.join(STAGES)}")
            if name in ("static", "build") and not isinstance(item, str):
                raise ValueError(f"stages[{i}]: stage {name!r} takes no settings; write it as '- {name}'")
            if name == "behaviour" and not isinstance(item, dict):
                raise ValueError(f"stages[{i}]: stage 'behaviour' needs its settings (model, and a budget for paid models)")
        return value

    @field_validator("stages")
    @classmethod
    def _order(cls, value: list[Stage]) -> list[Stage]:
        names = [stage_name(s) for s in value]
        for name in STAGES:
            if names.count(name) > 1:
                raise ValueError(f"stage {name!r} appears more than once")
        if names != sorted(names, key=STAGES.index):
            raise ValueError(f"stages must be in the order {' → '.join(STAGES)}, got {' → '.join(names)}")
        if "build" in names and "static" not in names:
            raise ValueError("'build' needs 'static' before it: the spec is approved after the static checks, and build starts only from an approved spec")
        if "behaviour" in names and "build" not in names:
            raise ValueError("'behaviour' needs 'build' before it: behaviour tests run in the build gate (ADR 0015 decision 12)")
        return value

    @field_validator("approvers")
    @classmethod
    def _unique(cls, value: list[Approver]) -> list[Approver]:
        names = [a.name for a in value]
        if len(set(names)) != len(names):
            raise ValueError("approver names must be unique")
        return value

    def stage_names(self) -> list[str]:
        return [stage_name(s) for s in self.stages]

    def behaviour(self) -> Behaviour | None:
        return next((s.behaviour for s in self.stages if isinstance(s, BehaviourStage)), None)


def pipeline_json_schema() -> dict:
    schema = Pipeline.model_json_schema()
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    schema["title"] = "Pipeline v0.1"
    return schema


def _field(loc: tuple) -> str:
    out = ""
    for part in loc:
        out += f"[{part}]" if isinstance(part, int) else (f".{part}" if out else str(part))
    return out


def parse_pipeline(data: Any) -> Pipeline:
    """Validate the shape. Raises ``PipelineError`` whose message names each failing field."""
    try:
        return Pipeline.model_validate(data)
    except ValidationError as exc:
        errors = exc.errors()
        # A stage is 'static', 'build' or a behaviour block. When the behaviour block has its own
        # error, the "should be 'static' or 'build'" alternative only adds noise.
        detailed = {e["loc"][:2] for e in errors if e["loc"][:1] == ("stages",) and "BehaviourStage" in e["loc"]}
        lines = []
        for err in errors:
            if err["type"] == "literal_error" and err["loc"][:2] in detailed:
                continue
            loc = tuple(p for p in err["loc"] if p not in ("BehaviourStage", "literal['static','build']"))
            msg = err["msg"].removeprefix("Value error, ")
            lines.append(f"{_field(loc) or '(top level)'}: {msg}")
        raise PipelineError("invalid pipeline:\n  " + "\n  ".join(dict.fromkeys(lines))) from None


def load_pipeline(path: str | Path) -> Pipeline:
    path = Path(path)
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise PipelineError(f"{path}: {exc}") from exc
    return parse_pipeline(data)


def _is_ed25519_public_pem(text: str) -> bool:
    match = re.search(r"-----BEGIN PUBLIC KEY-----\s*(.+?)\s*-----END PUBLIC KEY-----", text, re.DOTALL)
    if not match:
        return False
    try:
        der = base64.b64decode("".join(match.group(1).split()), validate=True)
    except (binascii.Error, ValueError):
        return False
    return len(der) == 44 and der.startswith(_ED25519_SPKI_PREFIX)


def _strings(node: Any, loc: str = "") -> list[tuple[str, str]]:
    if isinstance(node, dict):
        return [s for k, v in node.items() for s in _strings(v, f"{loc}.{k}" if loc else str(k))]
    if isinstance(node, list):
        return [s for i, v in enumerate(node) for s in _strings(v, f"{loc}[{i}]")]
    return [(loc, node)] if isinstance(node, str) else []


def inline_secrets(data: Any) -> list[str]:
    """Fields whose value looks like a credential, or equals a credential environment variable's value."""
    env_values = {v for k, v in os.environ.items() if _SECRET_ENV_NAME.search(k) and len(v) >= 8}
    found = []
    for loc, value in _strings(data):
        if any(p.search(value) for p in _SECRET_PATTERNS) or any(v in value for v in env_values):
            found.append(loc)
    return found


_PRIVATE_KEY = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")
# Every named file is read whole to look for a private key. Pipeline inputs are specs, policies
# and governance documents; a file larger than this is reported instead of skipped.
_MAX_SCAN_BYTES = 10 * 1024 * 1024


def _referenced_files(pipeline: Pipeline, base_dir: Path) -> list[tuple[str, str]]:
    """Every file the pipeline names, with the field that names it (directories expanded)."""
    s = pipeline.subject
    named = [(f"subject.{f}", getattr(s, f)) for f in ("spec", "policy", "catalog", "tasks", "mcp")]
    named += [(f"subject.sources[{i}]", src) for i, src in enumerate(s.sources)]
    named += [(f"approvers[{i}].public_key", a.public_key) for i, a in enumerate(pipeline.approvers)]
    out: list[tuple[str, str]] = []
    for field, rel in named:
        if rel is None:
            continue
        target = base_dir / rel
        if target.is_dir():
            out += [(field, p.relative_to(base_dir).as_posix()) for p in sorted(target.rglob("*")) if p.is_file()]
        elif target.is_file():
            out.append((field, rel))
    return out


AccessOf = Callable[[str], str | None]


def check_pipeline(
    pipeline: Pipeline,
    base_dir: str | Path,
    raw: Any = None,
    access_of: AccessOf | None = None,
) -> list[str]:
    """Problems found against the file system. An empty list means the pipeline can be run.

    ``base_dir`` is the pipeline file's directory. ``raw`` is the parsed YAML, for the
    inline-secret check. ``access_of`` maps a model reference to its profile's access
    (``api``, ``subscription``, ``local``) or None when unknown. Without it, every model
    is treated as paid and needs a budget.
    """
    base_dir = Path(base_dir)
    problems: list[str] = []

    def exists(field: str, rel: str | None, kind: str = "file") -> None:
        if rel is None:
            return
        target = base_dir / rel
        ok = target.exists() if kind == "any" else target.is_file()
        if not ok:
            problems.append(f"{field}: {rel} does not exist (relative to {base_dir})")
            return
        if base_dir.resolve() not in (target.resolve(), *target.resolve().parents):
            problems.append(f"{field}: {rel} resolves outside the pipeline's directory")

    s = pipeline.subject
    for field in ("spec", "policy", "catalog", "tasks", "mcp"):
        exists(f"subject.{field}", getattr(s, field))
    for i, src in enumerate(s.sources):
        exists(f"subject.sources[{i}]", src, kind="any")

    for i, approver in enumerate(pipeline.approvers):
        field = f"approvers[{i}].public_key"
        exists(field, approver.public_key)
        target = base_dir / approver.public_key
        if target.is_file():
            text = target.read_text(encoding="utf-8", errors="replace")
            if "PRIVATE KEY" in text:
                problems.append(f"{field}: {approver.public_key} is a private key; give the public key, and keep private keys out of the pipeline's files")
            elif not _is_ed25519_public_pem(text):
                problems.append(f"{field}: {approver.public_key} is not an Ed25519 public key in PEM (make one with `agent-factory keygen`)")

    for field, rel in _referenced_files(pipeline, base_dir):
        target = base_dir / rel
        try:
            if target.stat().st_size > _MAX_SCAN_BYTES:
                problems.append(f"{field}: {rel} is larger than {_MAX_SCAN_BYTES // (1024 * 1024)} MiB and cannot be checked for private keys")
                continue
            text = target.read_bytes().decode("utf-8", errors="replace")
        except OSError:
            continue
        if _PRIVATE_KEY.search(text) and not field.startswith("approvers"):
            problems.append(f"{field}: {rel} contains a private key; private keys must never be referenced from a pipeline")

    behaviour = pipeline.behaviour()
    if behaviour is not None:
        index = pipeline.stage_names().index("behaviour")
        access = access_of(behaviour.model) if access_of else None
        if behaviour.budget is None and access not in ("subscription", "local"):
            why = "is paid (access: api)" if access == "api" else "may be paid (its profile's access is not known)"
            problems.append(
                f"stages[{index}].behaviour.budget: {behaviour.model} {why}; declare budget.limit_eur "
                "(the provider's own hard cap stays the outer limit)"
            )

    if raw is not None:
        for loc in inline_secrets(raw):
            problems.append(f"{loc}: looks like a credential written inline; refer to credentials by environment variable name in the provider profile")

    return problems
