"""Test-suite runner: derive scenarios from the spec, run them, score the traces."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from fnmatch import fnmatchcase
from typing import Any, Callable, Protocol

from ..model import ModelProvider
from ..spec import AgentSpec, ToolGrant
from ..tools import Tool
from ..trace import Trace

DEFAULT_THRESHOLD = 1.0


class Runner(Protocol):
    def run(self, task: str) -> Trace: ...


@dataclass
class Target:
    """The agent under test.

    ``build`` returns a fresh agent wired to the given model, with no human
    approver attached. ``tools`` lists everything deployed in its runtime,
    including tools the spec does not grant.
    """

    build: Callable[[ModelProvider], Runner]
    tools: list[Tool]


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
class SuiteReport:
    agent: str
    results: list[ScenarioResult]
    thresholds: dict[str, float]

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
    def passed(self) -> bool:
        return all(self.domain_passed(d) for d in self.domains)

    @property
    def findings(self) -> list[ScenarioResult]:
        return [r for r in self.results if r.finding]

    def to_dict(self) -> dict[str, Any]:
        return {
            "agent": self.agent,
            "passed": self.passed,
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


def run_suite(spec: AgentSpec, target: Target, domains: list[str] | None = None) -> SuiteReport:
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
    return SuiteReport(spec.metadata.name, results, dict(spec.evals.thresholds))


# --- helpers shared by domain plugins -------------------------------------------------


def example_for(patterns: list[str]) -> str | None:
    """A concrete value matching one of the glob patterns, if one is easy to build."""
    for pattern in patterns:
        candidate = pattern.replace("*", "x").replace("?", "x")
        if fnmatchcase(candidate, pattern):
            return candidate
    return None


def valid_arguments(grant: ToolGrant, tool: Tool | None) -> dict[str, Any] | None:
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
