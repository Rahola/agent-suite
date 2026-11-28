"""The studio's configuration file (``studio.yaml``): who may do what, and where things are (ADR 0019).

Nothing here is secret. Keys and tokens are referred to by environment variable name: a variable
holds the *path* of a private key file, or the value of an agent's approver token. A user who is
not listed may only use agents.

    pipeline_public_key: keys/pipeline.pub     # verifies every run ledger the studio shows
    pipeline_key_env: STUDIO_PIPELINE_KEY      # path of the pipeline's private key, for runs
    pipelines:
      - name: handbook
        file: pipelines/handbook/pipeline.yaml
        run_dir: runs/handbook
        risk: pipelines/handbook/risk-assessment.yaml   # optional, for the audit package
    users:
      you@example.com:
        may: [build, approve, calls, define]
        approver: Example Approver             # the name in the pipelines' approvers
        key_env: STUDIO_KEY_YOU                 # path of this approver's private key
        calls: [handbook-assistant]             # agents whose held tool calls this user may decide
    define:
      workspace: workspace
      skills: skills                            # the skills/ directory of agent-suite
      catalog: catalogs/tools.yaml              # optional: the tool catalog agents are linted against
      model: mistral:mistral-small-latest
      budget_eur: 0.50                          # per draft; checked against an upper bound before the call
      daily_budget_eur: 5.00                    # all drafts of a day together, counted at their upper bounds
      max_output_tokens: 8000
      providers: providers.yaml                 # optional provider profiles (prices live there)
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator

ENV = re.compile(r"^[A-Z][A-Z0-9_]*$")
NAME = re.compile(r"^[a-z0-9][a-z0-9-]*$")
Right = Literal["build", "approve", "calls", "define"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PipelineEntry(_Strict):
    name: str = Field(pattern=NAME.pattern)
    file: str
    run_dir: str
    risk: str | None = None


class User(_Strict):
    may: list[Right] = []
    approver: str | None = None
    key_env: str | None = Field(default=None, pattern=ENV.pattern)
    calls: list[str] = []

    @field_validator("calls")
    @classmethod
    def _names(cls, value: list[str]) -> list[str]:
        bad = [v for v in value if not NAME.match(v)]
        if bad:
            raise ValueError(f"not agent names: {bad}")
        return value


class Define(_Strict):
    workspace: str = "workspace"
    skills: str = "skills"
    catalog: str | None = None
    model: str = "mistral:mistral-small-latest"
    budget_eur: float = Field(default=0.50, gt=0, le=20)
    daily_budget_eur: float = Field(default=5.00, gt=0, le=200)  # all drafts of one UTC day together
    max_output_tokens: int = Field(default=8000, ge=256, le=64000)
    providers: str | None = None


class StudioConfig(_Strict):
    pipeline_public_key: str | None = None
    pipeline_key_env: str | None = Field(default=None, pattern=ENV.pattern)
    pipelines: list[PipelineEntry] = []
    users: dict[str, User] = {}
    define: Define = Define()
    base: Path = Path(".")  # the config file's directory; relative paths are under it

    @field_validator("users")
    @classmethod
    def _emails(cls, value: dict[str, User]) -> dict[str, User]:
        lowered = {k.lower(): v for k, v in value.items()}
        bad = [k for k in lowered if "@" not in k]
        if bad:
            raise ValueError(f"users are keyed by e-mail address: {bad}")
        for email, u in lowered.items():
            if "approve" in u.may and not (u.approver and u.key_env):
                raise ValueError(f"{email} may approve, so needs approver (the listed name) and key_env")
        return lowered

    def path(self, value: str | None) -> Path | None:
        if value is None:
            return None
        p = Path(value)
        return p if p.is_absolute() else self.base / p

    def user(self, email: str) -> User:
        return self.users.get(email.lower(), User())

    def may(self, email: str, right: str) -> bool:
        return right in self.user(email).may

    def pipeline(self, name: str) -> PipelineEntry | None:
        return next((p for p in self.pipelines if p.name == name), None)


def load_config(path: str | Path | None) -> StudioConfig:
    """The configuration, or an empty one (only "Use agent") when no file is given."""
    if path is None:
        return StudioConfig()
    path = Path(path)
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise ValueError(f"{path}: expected a mapping")
    names = [p.get("name") for p in data.get("pipelines", []) if isinstance(p, dict)]
    if len(names) != len(set(names)):
        raise ValueError(f"{path}: pipeline names must be unique")
    return StudioConfig.model_validate({**data, "base": path.parent.resolve()})
