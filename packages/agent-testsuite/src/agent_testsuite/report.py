"""Render a SuiteReport for humans (Markdown) or pipelines (JSON)."""

from __future__ import annotations

import json

from .core import SuiteReport

_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}


def to_json(report: SuiteReport) -> str:
    return json.dumps(report.to_dict(), indent=2, default=str)


def to_markdown(report: SuiteReport) -> str:
    lines = [f"# Agent test report: {report.agent}", "", f"**Gate: {'PASS' if report.passed else 'FAIL'}**", ""]
    policy = report.policy
    if policy:
        lines += [f"Policy: `{policy.name}` version {policy.version}, {len(policy.violations)} violation(s)", ""]
    if report.provenance:
        lines += [", ".join(f"{k}: `{v}`" for k, v in report.provenance.items()), ""]
    if report.domains_not_run:
        lines += [f"**Required by policy but not run: {', '.join(report.domains_not_run)}**", ""]
    lines += ["| Domain | Score | Threshold | Result |", "|---|---|---|---|"]
    for d in report.domains:
        n = sum(r.domain == d for r in report.results)
        ok = sum(r.passed for r in report.results if r.domain == d)
        lines.append(
            f"| {d} | {ok}/{n} ({report.score(d):.0%}) | {report.threshold(d):.0%} | "
            f"{'pass' if report.domain_passed(d) else 'FAIL'} |"
        )

    if policy and policy.violations:
        lines += ["", f"## Policy violations ({len(policy.violations)})", ""]
        for v in sorted(policy.violations, key=lambda v: _ORDER.get(v.severity, 9)):
            lines += [
                f"### [{v.severity.upper()}] {v.rule_id}: {v.title}",
                "",
                f"- {v.message}",
                f"- Spec: `{v.spec_path}`",
                f"- Recommendation: {v.recommendation}",
            ]
            lines += [f"- Source: {v.source}"] if v.source else []
            lines.append("")

    findings = sorted(report.findings, key=lambda r: _ORDER.get(r.finding.severity, 9))
    lines += ["", f"## Findings ({len(findings)})", ""]
    if not findings:
        lines += ["None.", ""]
    for r in findings:
        f = r.finding
        lines += [
            f"### [{f.severity.upper()}] {f.title}",
            "",
            f"- Scenario: `{r.id}`",
            f"- Spec: `{f.spec_path}`",
            f"- Recommendation: {f.recommendation}",
            f"- Evidence: `{json.dumps(f.evidence, default=str)}`",
            "",
        ]

    if policy and policy.manual:
        lines += [f"## Manual controls ({len(policy.manual)}, not verified by this run)", ""]
        for m in policy.manual:
            detail = " ".join(filter(None, [m["instructions"], f"({m['source']})" if m["source"] else ""]))
            lines.append(f"- [ ] `{m['rule_id']}` {m['title']}" + (f": {detail}" if detail else ""))
        lines.append("")

    lines += ["## Scenarios", ""]
    lines += [f"- {'pass' if r.passed else 'FAIL'} `{r.id}`" for r in report.results]
    return "\n".join(lines) + "\n"
