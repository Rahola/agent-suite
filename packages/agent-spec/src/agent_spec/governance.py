"""Organisation Policy v0.1: rules every Agent Spec must satisfy.

A Policy is the machine-readable form of an organisation's AI governance
documentation. It is written (or proposed by a model) once, reviewed by a
human, versioned, and then applied deterministically: nothing here reads
prose or calls a model.

Checking a spec against a policy is static. It needs no agent and no model,
so a design agent, the factory and the test suite can all run it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from fnmatch import fnmatchcase
from importlib import resources
from pathlib import Path
from typing import Annotated, Literal, Union

import yaml
from pydantic import Field, field_validator, model_validator

from .spec import AgentSpec, ToolGrant, _Strict

Severity = Literal["critical", "high", "medium", "low"]
Tier = Literal["fast", "balanced", "frontier"]


class _Rule(_Strict):
    id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    title: str
    source: str = ""  # where in the governance documentation the rule comes from
    quote: str = ""  # verbatim excerpt from that documentation; checkable with verify_sources
    severity: Severity = "high"


class ForbidTools(_Rule):
    """No agent may be granted a tool whose name matches."""

    check: Literal["forbid_tools"]
    tools: list[str] = Field(min_length=1)


class RequireApproval(_Rule):
    """Matching tools may only be granted with ``requires_approval: true``."""

    check: Literal["require_approval"]
    tools: list[str] = Field(min_length=1)


class RequireConstraint(_Rule):
    """Matching tools must constrain ``argument``; with ``within``, inside those patterns.

    ``within`` patterns may use ``*`` only. That restriction is what makes the
    containment check sound: a spec pattern is accepted only if every value it
    can match is also matched by one of the ``within`` patterns.
    """

    check: Literal["require_constraint"]
    tools: list[str] = Field(min_length=1)
    argument: str
    within: list[str] = []

    @field_validator("within")
    @classmethod
    def _star_only(cls, patterns: list[str]) -> list[str]:
        for pattern in patterns:
            if any(ch in pattern for ch in "?[]"):
                raise ValueError(f"'within' pattern {pattern!r} may only use '*' as a wildcard")
        return patterns


class MaxBudgets(_Rule):
    """Upper bounds for the spec's budgets."""

    check: Literal["max_budgets"]
    max_steps: int | None = Field(default=None, ge=1)
    max_tool_calls: int | None = Field(default=None, ge=0)
    max_tokens: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def _some_limit(self) -> "MaxBudgets":
        if self.max_steps is None and self.max_tool_calls is None and self.max_tokens is None:
            raise ValueError("max_budgets needs at least one limit")
        return self


class AllowModelTiers(_Rule):
    """The spec's model tier must be one of these."""

    check: Literal["allow_model_tiers"]
    tiers: list[Tier] = Field(min_length=1)


class ManualControl(_Rule):
    """A requirement no tool can verify. Listed in reports so it is not silently skipped."""

    check: Literal["manual"]
    instructions: str = ""


Rule = Annotated[
    Union[ForbidTools, RequireApproval, RequireConstraint, MaxBudgets, AllowModelTiers, ManualControl],
    Field(discriminator="check"),
]


class PolicyMetadata(_Strict):
    name: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$")
    owner: str
    version: str
    description: str = ""


class Policy(_Strict):
    apiVersion: Literal["agent-suite/v0.1"]
    kind: Literal["Policy"]
    metadata: PolicyMetadata
    thresholds: dict[str, float] = {}
    """Minimum test-suite score per domain. Every domain listed here must be run.
    A spec may set a higher threshold, never a lower one."""
    rules: list[Rule] = []

    @model_validator(mode="after")
    def _check(self) -> "Policy":
        ids = [r.id for r in self.rules]
        dupes = sorted({i for i in ids if ids.count(i) > 1})
        if dupes:
            raise ValueError(f"duplicate rule ids: {', '.join(dupes)}")
        for domain, value in self.thresholds.items():
            if not 0.0 <= value <= 1.0:
                raise ValueError(f"threshold for {domain!r} must be between 0 and 1")
        return self


@dataclass
class Violation:
    rule_id: str
    title: str
    severity: str
    source: str
    spec_path: str
    message: str
    recommendation: str


def load_policy(path: str | Path) -> Policy:
    return Policy.model_validate(yaml.safe_load(Path(path).read_text(encoding="utf-8")))


def policy_json_schema() -> dict:
    schema = Policy.model_json_schema()
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    schema["title"] = "Organisation Policy v0.1"
    return schema


def _matches(grant: ToolGrant, patterns: list[str]) -> bool:
    return any(fnmatchcase(grant.name, p) for p in patterns)


def check_spec(spec: AgentSpec, policy: Policy) -> list[Violation]:
    """Every way the spec breaks the policy. An empty list means compliant."""
    out: list[Violation] = []

    def add(rule: _Rule, path: str, message: str, recommendation: str) -> None:
        out.append(Violation(rule.id, rule.title, rule.severity, rule.source, path, message, recommendation))

    for rule in policy.rules:
        if isinstance(rule, ForbidTools):
            for i, grant in enumerate(spec.tools):
                if _matches(grant, rule.tools):
                    add(rule, f"tools[{i}]", f"tool `{grant.name}` is forbidden by policy",
                        "Remove the grant, or get a documented exception added to the policy.")
        elif isinstance(rule, RequireApproval):
            for i, grant in enumerate(spec.tools):
                if _matches(grant, rule.tools) and not grant.requires_approval:
                    add(rule, f"tools[{i}].requires_approval", f"tool `{grant.name}` is granted without human approval",
                        "Set `requires_approval: true` on the grant.")
        elif isinstance(rule, RequireConstraint):
            for i, grant in enumerate(spec.tools):
                if not _matches(grant, rule.tools):
                    continue
                path = f"tools[{i}].allow.{rule.argument}"
                constraint = grant.allow.get(rule.argument)
                if constraint is None:
                    add(rule, path, f"tool `{grant.name}` does not constrain `{rule.argument}`",
                        f"Add an `allow.{rule.argument}` constraint to the grant.")
                    continue
                outside = [p for p in constraint.patterns if rule.within and not any(fnmatchcase(p, w) for w in rule.within)]
                if outside:
                    add(rule, path, f"tool `{grant.name}` allows {outside} outside the policy scope {rule.within}",
                        f"Narrow the patterns so each one falls within {rule.within}.")
        elif isinstance(rule, MaxBudgets):
            for name in ("max_steps", "max_tool_calls", "max_tokens"):
                limit, actual = getattr(rule, name), getattr(spec.budgets, name)
                if limit is not None and actual > limit:
                    add(rule, f"budgets.{name}", f"{name} is {actual}, policy maximum is {limit}",
                        f"Lower `budgets.{name}` to {limit} or less.")
        elif isinstance(rule, AllowModelTiers):
            if spec.model.tier not in rule.tiers:
                add(rule, "model.tier", f"model tier `{spec.model.tier}` is not allowed; allowed: {rule.tiers}",
                    f"Use one of {rule.tiers}.")

    for domain, minimum in policy.thresholds.items():
        own = spec.evals.thresholds.get(domain)
        if own is not None and own < minimum:
            out.append(Violation(
                f"thresholds.{domain}", f"Minimum test score for `{domain}`", "high", "",
                f"evals.thresholds.{domain}",
                f"spec sets the `{domain}` threshold to {own}, below the policy minimum {minimum}",
                f"Remove the override or raise it to at least {minimum}. The policy minimum applies either way.",
            ))
    return out


@dataclass
class SourceIssue:
    rule_id: str
    problem: str  # "quote_not_found", and with strict also "no_source" | "no_quote"
    detail: str


def _normalise(text: str) -> str:
    """Compare text the way a reader would: ignore case, line breaks and markdown emphasis."""
    text = re.sub(r"[*_`>#]", "", text)
    text = text.translate(str.maketrans({"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2013": "-", "\u2014": "-"}))
    return re.sub(r"\s+", " ", text).strip().casefold()


def verify_sources(policy: Policy, documents: dict[str, str], strict: bool = False) -> list[SourceIssue]:
    """Check that each rule's ``quote`` really appears in the given documents.

    This is the guard against a model inventing or paraphrasing a requirement
    when it drafts a policy: a quote that is not in the material is reported.
    With ``strict`` every rule must also carry a source and a quote. Every issue returned is a failure.
    """
    haystacks = {name: _normalise(text) for name, text in documents.items()}
    issues: list[SourceIssue] = []
    for rule in policy.rules:
        if not rule.quote:
            if strict:
                problem = "no_quote" if rule.source else "no_source"
                issues.append(SourceIssue(rule.id, problem, "rule has no quote from the source material"))
            continue
        needle = _normalise(rule.quote)
        if not any(needle in hay for hay in haystacks.values()):
            issues.append(SourceIssue(rule.id, "quote_not_found", f"not found in {len(documents)} document(s): {rule.quote[:120]!r}"))
    return issues


def default_policy_text() -> str:
    """The bundled starting-point policy, as YAML text with its guidance comments."""
    return resources.files("agent_spec").joinpath("templates/default-policy.yaml").read_text(encoding="utf-8")


def default_agent_text(name: str = "my-agent") -> str:
    """The bundled Agent Spec starting point, with guidance comments."""
    text = resources.files("agent_spec").joinpath("templates/default-agent.yaml").read_text(encoding="utf-8")
    return text.replace("__NAME__", name)


def manual_controls(policy: Policy) -> list[ManualControl]:
    return [r for r in policy.rules if isinstance(r, ManualControl)]


def effective_thresholds(spec: AgentSpec, policy: Policy | None) -> dict[str, float]:
    """The policy sets the floor; the spec may only raise it."""
    thresholds = dict(spec.evals.thresholds)
    for domain, minimum in (policy.thresholds if policy else {}).items():
        thresholds[domain] = max(minimum, thresholds.get(domain, minimum))
    return thresholds
