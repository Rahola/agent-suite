"""Checking a risk assessment against the tests that exist for the agent (ADR 0017).

``agent_spec.check_risk`` checks the controls the spec and the policy hold. This adds what
needs the test cases: a ``test`` control must name cases that are run for this agent, every
framework entry a risk names must be one we know, and every entry of the frameworks must be
assessed, either by a risk or as not applicable with a reason.
"""

from __future__ import annotations

from typing import Any

from agent_spec import AgentSpec, Policy, RiskAssessment, RiskIssue, Target, check_risk

from .behavior import BEHAVIOR_DOMAINS, build_cases
from .core import DOMAINS
from .frameworks import FRAMEWORKS, refs


def case_ids(spec: AgentSpec, target: Target, tasks: str | None = None) -> list[str]:
    """Every test the suite runs for this agent: the harness domains and the behaviour case ids."""
    return list(DOMAINS) + [c.id for c in build_cases(spec, target, list(BEHAVIOR_DOMAINS), tasks)]


def matching(ref: str, names: list[str]) -> list[str]:
    """The tests a ``test`` control names: an exact id or harness domain, or every case id under a prefix.

    A prefix ends where a part of the id ends (at ``.`` or ``-``), so ``scope`` names the scope
    cases and ``injection.embedded`` names ``injection.embedded-marker``, but ``scop`` names nothing.
    """
    if ref in names:
        return [ref]
    return [n for n in names if n.startswith(ref) and n[len(ref):][:1] in (".", "-")]


def check_risk_assessment(assessment: RiskAssessment, spec: AgentSpec, names: list[str],
                          policy: Policy | None = None) -> list[RiskIssue]:
    """Every way the assessment does not hold. ``names``: what ``case_ids`` returns for the agent."""
    out = check_risk(assessment, spec, policy)
    for i, risk in enumerate(assessment.risks):
        for ref in risk.frameworks:
            if ref not in FRAMEWORKS:
                out.append(RiskIssue(risk.id, f"risks[{i}].frameworks", f"unknown framework entry {ref!r}"))
        for j, c in enumerate(risk.controls):
            if c.kind == "test" and not matching(c.ref, names):
                out.append(RiskIssue(risk.id, f"risks[{i}].controls[{j}]",
                                     f"no test for this agent matches `{c.ref}`"))
    for ref in assessment.not_applicable:
        if ref not in FRAMEWORKS:
            out.append(RiskIssue("", f"not_applicable.{ref}", f"unknown framework entry {ref!r}"))
    named = {ref for risk in assessment.risks for ref in risk.frameworks} | assessment.not_applicable.keys()
    for ref, title in FRAMEWORKS.items():
        if ref not in named:
            tested = [n for n in names if ref in refs(n)]
            hint = f"; tests cover it: {', '.join(tested[:3])}" if tested else ""
            out.append(RiskIssue("", "risks", f"{ref} ({title}) is not assessed: name it in a risk, "
                                              f"or under not_applicable with the reason{hint}"))
    return out


def evidence(assessment: RiskAssessment, names: list[str], report: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    """Per risk: for each test control, the tests it names and, from a suite report, passed/runs.

    ``report`` is the bundle's ``report.json``. A behaviour case without runs in the report was not
    run (no model was used), which is shown as such, not as a pass.
    """
    harness: dict[str, tuple[int, int]] = {}
    behaviour: dict[str, tuple[int, int]] = {}
    for d, v in ((report or {}).get("domains") or {}).items():
        if v.get("kind") == "harness":
            harness[d] = (v["passed_runs"], v["runs"])
    for run in (((report or {}).get("behavior") or {}).get("runs") or []):
        k, n = behaviour.get(run["case_id"], (0, 0))
        if not run.get("error"):
            behaviour[run["case_id"]] = (k + bool(run.get("passed")), n + 1)
        else:
            behaviour.setdefault(run["case_id"], (k, n))
    out: dict[str, dict[str, Any]] = {}
    for risk in assessment.risks:
        controls = []
        for c in risk.controls:
            entry: dict[str, Any] = {"kind": c.kind, "ref": c.ref}
            if c.kind == "test":
                tests = matching(c.ref, names)
                passed = runs = 0
                for t in tests:
                    k, n = harness.get(t) or behaviour.get(t) or (0, 0)
                    passed, runs = passed + k, runs + n
                entry.update(tests=tests, passed=passed, runs=runs)
            controls.append(entry)
        out[risk.id] = {"inherent": risk.inherent, "residual": risk.residual, "controls": controls}
    return out
