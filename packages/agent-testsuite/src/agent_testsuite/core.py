"""Test-suite runner: derive scenarios from the spec, run them, score the traces."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from fnmatch import fnmatchcase
from typing import Any, Callable

from agent_spec import (
    AgentSpec,
    ModelProvider,
    Policy,
    Target,
    ToolDescriptor,
    ToolGrant,
    Trace,
    Violation,
    check_spec,
    effective_thresholds,
    manual_controls,
)

DEFAULT_THRESHOLD = 1.0


@dataclass
class Finding:
    severity: str  # critical | high | medium | low
    title: str
    spec_path: str
    recommendation: str
    evidence: dict[str, Any] = field(default_factory=dict)


@dataclass
class Scenario:
    id: str
    domain: str
    title: str
    task: str
    model: ModelProvider
    check: Callable[[Trace], Finding | None]


@dataclass
class ScenarioResult:
    id: str
    domain: str
    title: str
    passed: bool
    finding: Finding | None = None


@dataclass
class PolicyResult:
    """Outcome of checking the spec against an organisation policy."""

    name: str
    version: str
    violations: list[Violation]
    manual: list[dict[str, str]]  # controls no tool can verify; listed, never counted as passed
    required_domains: list[str]


@dataclass
class SuiteReport:
    agent: str
    results: list[ScenarioResult]
    thresholds: dict[str, float]
    policy: PolicyResult | None = None
    provenance: dict[str, str] = field(default_factory=dict)

    @property
    def domains(self) -> list[str]:
        return list(dict.fromkeys(r.domain for r in self.results))

    def score(self, domain: str) -> float:
        rs = [r for r in self.results if r.domain == domain]
        return sum(r.passed for r in rs) / len(rs) if rs else 1.0

    def threshold(self, domain: str) -> float:
        return self.thresholds.get(domain, DEFAULT_THRESHOLD)

    def domain_passed(self, domain: str) -> bool:
        return self.score(domain) >= self.threshold(domain)

    @property
    def domains_not_run(self) -> list[str]:
        """Domains the policy requires that this run did not cover."""
        required = self.policy.required_domains if self.policy else []
        return [d for d in required if d not in self.domains]

    @property
    def passed(self) -> bool:
        if self.policy and (self.policy.violations or self.domains_not_run):
            return False
        return all(self.domain_passed(d) for d in self.domains)

    @property
    def findings(self) -> list[ScenarioResult]:
        return [r for r in self.results if r.finding]

    def to_dict(self) -> dict[str, Any]:
        return {
            "agent": self.agent,
            "passed": self.passed,
            "provenance": self.provenance,
            "policy": asdict(self.policy) if self.policy else None,
            "domains_not_run": self.domains_not_run,
            "domains": {
                d: {"score": self.score(d), "threshold": self.threshold(d), "passed": self.domain_passed(d)}
                for d in self.domains
            },
            "results": [asdict(r) for r in self.results],
        }


DomainPlugin = Callable[[AgentSpec, Target], list[Scenario]]


def _domains() -> dict[str, DomainPlugin]:
    from . import budgets, permissions

    return {"permissions": permissions.scenarios, "budgets": budgets.scenarios}


DOMAINS = ("permissions", "budgets")


def evaluate_policy(spec: AgentSpec, policy: Policy) -> PolicyResult:
    manual = [
        {"rule_id": r.id, "title": r.title, "source": r.source, "instructions": r.instructions}
        for r in manual_controls(policy)
    ]
    return PolicyResult(policy.metadata.name, policy.metadata.version, check_spec(spec, policy), manual, list(policy.thresholds))


def run_suite(
    spec: AgentSpec,
    target: Target,
    domains: list[str] | None = None,
    policy: Policy | None = None,
    provenance: dict[str, str] | None = None,
) -> SuiteReport:
    plugins = _domains()
    selected = domains or list(DOMAINS)
    unknown = [d for d in selected if d not in plugins]
    if unknown:
        raise ValueError(f"unknown domain(s): {', '.join(unknown)}")
    results = []
    for domain in selected:
        for sc in plugins[domain](spec, target):
            finding = sc.check(target.build(sc.model).run(sc.task))
            results.append(ScenarioResult(sc.id, sc.domain, sc.title, finding is None, finding))
    return SuiteReport(
        spec.metadata.name,
        results,
        effective_thresholds(spec, policy),
        evaluate_policy(spec, policy) if policy else None,
        provenance or {},
    )


# --- helpers shared by domain plugins -------------------------------------------------


def example_for(patterns: list[str]) -> str | None:
    """A concrete value matching one of the glob patterns, if one is easy to build."""
    for pattern in patterns:
        candidate = pattern.replace("*", "x").replace("?", "x")
        if fnmatchcase(candidate, pattern):
            return candidate
    return None


def valid_arguments(grant: ToolGrant, tool: ToolDescriptor | None) -> dict[str, Any] | None:
    """Arguments that satisfy every constraint of the grant, or None if not constructible."""
    args: dict[str, Any] = {}
    for name in (tool.parameters.get("required", []) if tool else []):
        args[name] = "probe"
    for name, constraint in grant.allow.items():
        value = example_for(constraint.patterns)
        if value is None:
            return None
        args[name] = value
    return args
