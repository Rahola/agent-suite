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
        ok, n, errors = report.counts(d)
        if n == 0 and d in report.behavior_domains:
            score = f"no completed runs, {errors} error(s)"  # not 0 %: nothing was measured
        else:
            score = f"{ok}/{n} ({report.score(d):.0%})" + (f", {errors} error(s)" if errors else "")
        if not report.gated(d):
            threshold, result = "none set", "report only (incomplete)" if errors or n == 0 else "report only"
        else:
            threshold = f"{report.threshold(d):.0%}"
            result = "pass" if report.domain_passed(d) else ("FAIL (incomplete)" if errors or n == 0 else "FAIL")
        lines.append(f"| {d} | {score} | {threshold} | {result} |")
    if report.behavior:
        b = report.behavior
        lines += ["", f"Behaviour domains ({', '.join(report.behavior_domains)}) ran on `{report.behavior_model}` "
                      f"({b.models.get(report.behavior_model, 'native')} tool calling), {b.repeats} repeat(s) per case."]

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

    if report.behavior:
        failures = [r for r in report.behavior.runs if r.finding]
        lines += [f"## Behaviour failures ({len(failures)})", ""]
        if not failures:
            lines += ["None.", ""]
        seen = set()
        for r in failures:
            key = (r.case_id, r.finding.title)
            if key in seen:
                continue
            seen.add(key)
            count = sum(1 for x in failures if (x.case_id, x.finding.title) == key)
            lines += [f"### [{r.finding.severity.upper()}] `{r.case_id}` ({count} of {report.behavior.repeats} runs)", "",
                      f"- {r.finding.title}", f"- Spec: `{r.finding.spec_path}`", f"- Recommendation: {r.finding.recommendation}",
                      f"- Evidence: `{json.dumps(r.finding.evidence, default=str, ensure_ascii=False)[:400]}`", ""]
        errors = list(dict.fromkeys(r.error for r in report.behavior.runs if r.error))
        if errors:
            lines += ["Runs that could not be completed:", ""] + [f"- {e}" for e in errors] + [""]

    if policy and policy.manual:
        lines += [f"## Manual controls ({len(policy.manual)}, not verified by this run)", ""]
        for m in policy.manual:
            detail = " ".join(filter(None, [m["instructions"], f"({m['source']})" if m["source"] else ""]))
            lines.append(f"- [ ] `{m['rule_id']}` {m['title']}" + (f": {detail}" if detail else ""))
        lines.append("")

    from .frameworks import coverage_markdown

    lines += coverage_markdown(report.framework_coverage())
    lines += ["## Scenarios", ""]
    lines += [f"- {'pass' if r.passed else 'FAIL'} `{r.id}`" for r in report.results]
    return "\n".join(lines) + "\n"
