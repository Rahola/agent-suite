"""Stage 5, build and gate (ADR 0015 decision 12): the factory's stage 1 through its library API.

No model is called here. The build runs the harness domains against the agent as the
runtime will serve it, with the policy the pipeline names. The thresholds are the policy's
(the spec may only raise them); the runner passes nothing that could change them.

When the policy sets a threshold for a behaviour domain:

- without a ``behaviour`` stage, the build runs alone and its gate fails, because those
  domains were not run (ADR 0015 decision 12);
- with a ``behaviour`` stage, stages 5 and 6 are one ``build --model`` call, which #26 adds.
  This version refuses that case instead of running half of it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from agent_factory.build import FactoryError, build_bundle
from agent_spec import effective_thresholds, load_policy, load_spec, verify_bundle
from agent_spec.ledger import Check, DomainResult, Ledger
from agent_spec.pipeline import Pipeline
from agent_testsuite.behavior import BEHAVIOR_DOMAINS
from agent_testsuite.core import DEFAULT_THRESHOLD

BUNDLE_DIR = "bundle"

BuildFn = Callable[..., dict[str, Any]]


def not_yet(pipeline: Pipeline, thresholds: dict[str, float]) -> str | None:
    """Why this version cannot run the stage at all (exit 2, nothing recorded), or None.

    ``thresholds`` are the effective thresholds (see ``thresholds``).
    """
    if "behaviour" in pipeline.stage_names() and any(d in BEHAVIOR_DOMAINS for d in thresholds):
        return ("the policy sets a behaviour threshold, so build and behaviour run as one `build --model` call "
                "(ADR 0015 decision 12); the runner adds that with #26")
    return None


@dataclass
class Outcome:
    passed: bool
    checks: list[Check] = field(default_factory=list)
    results: dict[str, DomainResult] = field(default_factory=dict)
    note: str = ""


def precondition(ledger: Ledger) -> str | None:
    """Why ``build`` may not start, or None. It needs the latest spec revision approved and not stale."""
    latest = ledger.latest("static")
    if latest is None:
        return "the static checks have not run"
    if latest.status == "approved":
        return None
    if latest.status == "stale":
        return f"the spec approval of static revision {latest.revision} is stale: an input changed after it was approved"
    return f"the spec is not approved (static revision {latest.revision} is {latest.status})"


def inputs(pipeline: Pipeline) -> list[str]:
    """The files the build reads, relative to the pipeline file (the pipeline file itself is added by the runner)."""
    s = pipeline.subject
    return [f for f in (s.spec, s.policy, s.catalog, s.tasks, s.mcp) if f]


def thresholds(pipeline: Pipeline, base: Path) -> dict[str, float]:
    """The effective thresholds: the policy's, raised where the spec raises them. Loaded once per run."""
    return effective_thresholds(load_spec(base / pipeline.subject.spec), load_policy(base / pipeline.subject.policy))


def _command(pipeline: Pipeline, out: str) -> str:
    s = pipeline.subject
    parts = ["agent-factory build", s.spec, "--out", out, "--policy", s.policy]
    for flag, value in (("--catalog", s.catalog), ("--tasks", s.tasks), ("--tools", s.tools), ("--mcp", s.mcp)):
        if value:
            parts += [flag, value]
    return " ".join(parts)


def _results(report: Any) -> dict[str, DomainResult]:
    """Each domain's score against its threshold, from the gate's report, including required domains that did not run."""
    results = {}
    for domain in report.domains:
        passed, runs, _ = report.counts(domain)
        results[domain] = DomainResult(passed=passed, runs=runs, threshold=report.threshold(domain) if report.gated(domain) else None)
    for domain in report.domains_not_run:
        results[domain] = DomainResult(passed=0, runs=0, threshold=report.threshold(domain))
    return results


def _below(report: Any, results: dict[str, DomainResult]) -> list[str]:
    lines = [f"{d}: not run, and the policy requires it (threshold {results[d].threshold})" for d in report.domains_not_run]
    for domain in report.domains:
        if not report.domain_passed(domain):
            r = results[domain]
            lines.append(f"{domain}: {r.passed}/{r.runs} passed, below the threshold {r.threshold}")
    return lines


def run_build(pipeline: Pipeline, base: Path, run_dir: Path, out: Path, thresholds: dict[str, float],
              build_fn: BuildFn = build_bundle) -> Outcome:
    """Build the bundle into ``out`` (inside ``run_dir``) and say what to record.

    ``thresholds`` only label the recorded results; the gate itself reads them from the policy file.
    """
    s = pipeline.subject
    rel_out = out.relative_to(run_dir).as_posix()
    command = _command(pipeline, rel_out)
    kwargs: dict[str, Any] = {
        "spec_path": base / s.spec,
        "out": out,
        "policy_path": base / s.policy,
        "catalog_path": base / s.catalog if s.catalog else None,
        "tasks_path": base / s.tasks if s.tasks else None,
        "tools_ref": s.tools,
        "mcp_config": base / s.mcp if s.mcp else None,
        "force": True,
    }
    try:
        manifest = build_fn(**kwargs)
    except FactoryError as exc:
        if exc.report is None:
            return Outcome(False, [Check(command=command, exit=1, findings=[str(exc), *exc.details])], note=f"build refused: {exc}")
        results = _results(exc.report)
        below = _below(exc.report, results)
        findings = [str(exc), *below, *(d for d in exc.details if not d.startswith("not run: "))]
        return Outcome(False, [Check(command=command, exit=1, findings=findings)], results,
                       note="the gate failed: " + "; ".join(below or exc.details or [str(exc)]))
    except Exception as exc:  # an unexpected error in the build is a failed stage on the record, not a lost one
        error = f"{type(exc).__name__}: {exc}"
        return Outcome(False, [Check(command=command, exit=1, findings=[f"the build stopped with an unexpected error: {error}"])],
                       note=f"the build stopped with an unexpected error: {error}")

    gate = manifest["gate"]
    results = {d: DomainResult(passed=v["passed"], runs=v["runs"], threshold=thresholds.get(d, DEFAULT_THRESHOLD))
               for d, v in gate["domains"].items()}
    manual = gate.get("manual_controls") or []
    build_check = Check(command=command, exit=0, findings=[f"bundle digest {manifest['digest']}",
                                                            *(f"manual control still open: {m}" for m in manual)])
    problems = verify_bundle(out)
    verify_check = Check(command=f"agent-factory verify {rel_out}", exit=1 if problems else 0, findings=problems)
    note = f"bundle {manifest['digest']}" + (f"; open manual controls: {', '.join(manual)}" if manual else "")
    return Outcome(not problems, [build_check, verify_check], results, note)
