"""The remaining file contracts as models, with their JSON Schemas (ADR 0020 S7, left from S2).

Each model describes a file one package writes and another reads:

- ``ApprovalRecord``: what an approver signs for a spec or agent approval (agent-pipeline, ADR 0015);
- ``BudgetRecord``: what an approver signs to confirm a budget (agent-pipeline, ADR 0015);
- ``RegistryEntry``: one deployed agent in a registry (agent-ops, ADR 0013);
- ``AuditPackageManifest``: ``package.json`` of an audit package (agent-factory, ADR 0017);
- ``SkillResult``: one recorded ``agent-suite skill-test`` result (agent-testsuite), read by the skill catalog.

The models name the fields readers rely on and allow more, so a writer can add a field without a new format; a
field that changes meaning gets a new format constant in ``formats.py``. Each writer's tests check that what it
writes is valid here.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from .formats import APPROVAL_FORMAT, AUDIT_PACKAGE_FORMAT, BUDGET_FORMAT, REGISTRY_ENTRY_FORMAT, SKILL_RESULT_FORMAT
from .ledger import FileDigest

SHA256 = r"^sha256:[0-9a-f]{64}$"
HEX64 = r"^[0-9a-f]{64}$"


class _Open(BaseModel):
    model_config = ConfigDict(extra="allow")


class ApprovalRecord(_Open):
    """The exact statement an approver signs (``payload`` in agent_pipeline.approvals), without the signature."""

    format: Literal[APPROVAL_FORMAT]
    run: str = Field(min_length=1)
    stage: Literal["static", "behaviour"]
    revision: int = Field(ge=1)
    by: str = Field(min_length=1)
    at: datetime
    approved: list[FileDigest] = Field(min_length=1)
    note: str | None = None
    minutes: int | None = Field(default=None, ge=0)


class BudgetRecord(_Open):
    """The exact statement an approver signs to confirm the behaviour budget, without the signature."""

    format: Literal[BUDGET_FORMAT]
    run: str = Field(min_length=1)
    action: Literal["confirm-budget"]
    by: str = Field(min_length=1)
    at: datetime
    stage: Literal["behaviour"]


class RegistryStatus(_Open):
    state: Literal["unverified", "verified", "failed"]
    checked: str | None = None
    problems: list[str] = []


class RegistryEntry(_Open):
    """One deployed agent, from its deployment record, with the last check against the running service."""

    format: Literal[REGISTRY_ENTRY_FORMAT]
    name: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$")
    version: str
    target: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$")
    url: str | None = None
    image: str
    model: str
    bundle_digest: str
    spec_sha256: str
    policy: str | None = None
    require_token: bool = True
    card: dict[str, Any] = {}
    attestation: dict[str, Any] | None = None
    registered: str
    status: RegistryStatus


class AuditPackageManifest(_Open):
    """``package.json``: what the audit package holds, with a digest over every file and the metadata."""

    format: Literal[AUDIT_PACKAGE_FORMAT]
    agent: str
    version: str
    bundle_digest: str
    risk_assessment: dict[str, Any]
    draft: bool
    contents: dict[str, bool]
    checks: dict[str, Any]
    builder: dict[str, str]
    created: str
    files: dict[str, str]  # path inside the package -> sha256 hex
    digest: str = Field(pattern=SHA256)


class SkillVersion(_Open):
    id: str = Field(min_length=1)
    version: str
    sha256: str


class SkillResult(_Open):
    """One skill tested on one model: evidence only if ``passed`` and ``complete`` on the skill as it is now."""

    format: Literal[SKILL_RESULT_FORMAT]
    collection: str = Field(min_length=1)
    skill: SkillVersion
    model: str = Field(min_length=1)
    repeats: int = Field(ge=1)
    threshold: float = Field(ge=0, le=1)
    date: str
    passed: bool
    complete: bool
    domains: dict[str, Any]
    failures: list[dict[str, Any]] = []


RECORDS: dict[str, type[BaseModel]] = {
    "approval": ApprovalRecord, "budget-confirmation": BudgetRecord, "registry-entry": RegistryEntry,
    "audit-package": AuditPackageManifest, "skill-result": SkillResult,
}


def record_json_schema(kind: str) -> dict[str, Any]:
    """The JSON Schema of one of ``RECORDS`` (``agent-suite schema --kind <kind>``)."""
    schema = RECORDS[kind].model_json_schema()
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    return schema
