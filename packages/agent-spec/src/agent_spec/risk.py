"""Risk Assessment v0.1: one agent's risks, and the controls that hold each of them (ADR 0017).

A risk assessment is written by a person, or drafted by a skill, for one Agent Spec. Every
control points at something that can be checked: a test case, a tool grant's constraint or
approval, a budget, a policy rule or a release artefact. A control that nothing can check is
written as ``manual`` with an owner, so it is listed rather than silently trusted.

The checks here are static and need only the spec and the policy. Whether a ``test`` control
names a case that exists, and whether every framework entry has been assessed, is checked by
the test suite (``agent-suite risk check``), which knows the cases.
"""

from __future__ import annotations

import datetime as _dt
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import yaml
from pydantic import Field, model_validator

from .governance import Policy
from .spec import AgentSpec, Budgets, _Strict

Level = Literal["low", "medium", "high"]
LEVELS: tuple[str, ...] = ("low", "medium", "high")

ControlKind = Literal["test", "approval", "constraint", "not_granted", "budget", "policy", "release", "manual"]
RELEASE_EVIDENCE = ("sbom", "attestation", "ledger", "catalog")


def rating(likelihood: str, impact: str) -> str:
    """The inherent level of a risk: the product of likelihood and impact on a 3 x 3 matrix."""
    score = (LEVELS.index(likelihood) + 1) * (LEVELS.index(impact) + 1)
    return "low" if score <= 2 else "medium" if score <= 4 else "high"


class RiskMetadata(_Strict):
    agent: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$")  # the spec's metadata.name
    owner: str
    version: str
    description: str = ""


class Context(_Strict):
    """What the agent is used for, as far as it changes the risk."""

    users: str = ""
    data: list[str] = []
    decisions: str = ""  # what follows from the agent's answers, and who acts on them


class Control(_Strict):
    kind: ControlKind
    ref: str = ""
    """test: a case id, a case id prefix or a harness domain; approval / not_granted: a tool name;
    constraint: ``tool.argument``; budget: a budget field; policy: a rule id; release: one of
    sbom, attestation, ledger, catalog; manual: empty."""
    description: str = ""
    owner: str = ""  # who carries out a manual control

    @model_validator(mode="after")
    def _shape(self) -> "Control":
        if self.kind == "manual":
            if not self.description or not self.owner:
                raise ValueError("a manual control needs a description and an owner")
        elif not self.ref:
            raise ValueError(f"a {self.kind} control needs a ref")
        if self.kind == "constraint" and "." not in self.ref:
            raise ValueError(f"constraint ref {self.ref!r} must be tool.argument")
        if self.kind == "budget" and self.ref not in Budgets.model_fields:
            raise ValueError(f"budget ref {self.ref!r} must be one of {sorted(Budgets.model_fields)}")
        if self.kind == "release" and self.ref not in RELEASE_EVIDENCE:
            raise ValueError(f"release ref {self.ref!r} must be one of {list(RELEASE_EVIDENCE)}")
        return self


class Acceptance(_Strict):
    by: str
    reason: str


class Risk(_Strict):
    id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    title: str
    description: str = ""
    frameworks: list[str] = []  # OWASP / MITRE ATLAS entries, e.g. LLM01, ASI06, AML.T0080
    likelihood: Level
    impact: Level
    controls: list[Control] = Field(min_length=1)
    residual: Level
    acceptance: Acceptance | None = None  # required when the residual risk is high

    @property
    def inherent(self) -> str:
        return rating(self.likelihood, self.impact)


class Approval(_Strict):
    by: str
    date: _dt.date
    note: str = ""


class RiskAssessment(_Strict):
    apiVersion: Literal["agent-suite/v0.1"]
    kind: Literal["RiskAssessment"]
    metadata: RiskMetadata
    context: Context = Context()
    risks: list[Risk] = Field(min_length=1)
    not_applicable: dict[str, str] = {}
    """Framework entries that do not apply to this agent, each with the reason."""
    approval: Approval | None = None  # absent: a draft

    @model_validator(mode="after")
    def _unique(self) -> "RiskAssessment":
        ids = [r.id for r in self.risks]
        dupes = sorted({i for i in ids if ids.count(i) > 1})
        if dupes:
            raise ValueError(f"duplicate risk ids: {', '.join(dupes)}")
        return self


@dataclass
class RiskIssue:
    risk_id: str  # "" for the assessment as a whole
    path: str
    message: str


def load_risk_assessment(path: str | Path) -> RiskAssessment:
    return RiskAssessment.model_validate(yaml.safe_load(Path(path).read_text(encoding="utf-8")))


def risk_json_schema() -> dict:
    schema = RiskAssessment.model_json_schema()
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    schema["title"] = "Risk Assessment v0.1"
    return schema


def check_risk(assessment: RiskAssessment, spec: AgentSpec, policy: Policy | None = None) -> list[RiskIssue]:
    """Every way the assessment does not hold against the spec and the policy. Empty means it holds.

    A control must point at something the spec or the policy really has: an approval at a grant
    that requires approval, a constraint at a constrained argument, ``not_granted`` at a tool the
    spec does not grant, a policy control at a rule of the policy given.
    """
    out: list[RiskIssue] = []
    if assessment.metadata.agent != spec.metadata.name:
        out.append(RiskIssue("", "metadata.agent",
                             f"the assessment is for {assessment.metadata.agent!r}, but the spec is {spec.metadata.name!r}"))
    rule_ids = {r.id for r in policy.rules} if policy else set()
    for i, risk in enumerate(assessment.risks):
        here = f"risks[{i}]"
        if LEVELS.index(risk.residual) > LEVELS.index(risk.inherent):
            out.append(RiskIssue(risk.id, f"{here}.residual",
                                 f"residual {risk.residual} is above the inherent {risk.inherent} "
                                 f"({risk.likelihood} likelihood, {risk.impact} impact); controls do not raise a risk"))
        if risk.residual == "high" and risk.acceptance is None:
            out.append(RiskIssue(risk.id, f"{here}.acceptance",
                                 "a high residual risk needs an acceptance: who accepts it, and why"))
        for j, c in enumerate(risk.controls):
            at = f"{here}.controls[{j}]"
            if c.kind == "approval":
                grant = spec.grant(c.ref)
                if grant is None:
                    out.append(RiskIssue(risk.id, at, f"the spec does not grant `{c.ref}`, so no approval holds it"))
                elif not grant.requires_approval:
                    out.append(RiskIssue(risk.id, at, f"`{c.ref}` is granted without requires_approval"))
            elif c.kind == "constraint":
                tool, _, argument = c.ref.partition(".")
                grant = spec.grant(tool)
                if grant is None:
                    out.append(RiskIssue(risk.id, at, f"the spec does not grant `{tool}`"))
                elif argument not in grant.allow:
                    out.append(RiskIssue(risk.id, at, f"`{tool}` does not constrain `{argument}`"))
            elif c.kind == "not_granted":
                if spec.grant(c.ref) is not None:
                    out.append(RiskIssue(risk.id, at, f"the control says `{c.ref}` is not granted, but the spec grants it"))
            elif c.kind == "policy":
                if policy is None:
                    out.append(RiskIssue(risk.id, at, f"policy rule `{c.ref}` cannot be checked without the policy"))
                elif c.ref not in rule_ids:
                    out.append(RiskIssue(risk.id, at, f"the policy {policy.metadata.name} has no rule `{c.ref}`"))
    named = {ref for risk in assessment.risks for ref in risk.frameworks}
    for ref in sorted(named & assessment.not_applicable.keys()):
        out.append(RiskIssue("", f"not_applicable.{ref}", f"{ref} is marked not applicable, but a risk names it"))
    for ref, reason in assessment.not_applicable.items():
        if not reason.strip():
            out.append(RiskIssue("", f"not_applicable.{ref}", f"{ref} is marked not applicable without a reason"))
    return out


def manual_risk_controls(assessment: RiskAssessment) -> list[tuple[str, Control]]:
    return [(r.id, c) for r in assessment.risks for c in r.controls if c.kind == "manual"]
