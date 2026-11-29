"""Command line: ``agent-suite validate | schema | lint | spec | catalog | policy | risk | test | run | compare``."""

from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import os
import sys
from dataclasses import asdict
from pathlib import Path

from pydantic import ValidationError

import yaml

from agent_spec import (
    AgentSpec,
    Policy,
    Target,
    catalog_from_tools,
    catalog_json_schema,
    check_catalog,
    check_spec,
    default_agent_text,
    default_policy_text,
    effective_thresholds,
    PipelineError,
    check_pipeline,
    json_schema,
    ledger_json_schema,
    parse_pipeline,
    pipeline_json_schema,
    load_catalog,
    load_policy,
    load_risk_assessment,
    load_spec,
    manual_risk_controls,
    risk_json_schema,
    farm_json_schema,
    RECORDS,
    record_json_schema,
    deployment_json_schema,
    spec_changes,
    manual_controls,
    policy_json_schema,
    verify_sources,
)

from . import __version__
from .behavior import BEHAVIOR_DOMAINS, build_cases
from .compare import run_compare
from .http_target import DEPLOYED, DeployedModel
from .compare import to_json as compare_json
from .compare import to_markdown as compare_markdown
from .recording import RecordingModel
from .gate import profile_access

from .core import DOMAINS, run_suite
from .report import to_json, to_markdown

# Aliases resolved by name at run time, so this package never imports a runtime.
BUILTIN_TARGETS = {
    "reference": "agent_runtime.reference:reference",
    "reference-unenforced": "agent_runtime.reference:reference_unenforced",
    "http": "agent_testsuite.http_target:http_target",  # a running agent at $AGENT_URL
}


def _load_target(name: str, spec: AgentSpec) -> Target:
    module, _, attr = BUILTIN_TARGETS.get(name, name).partition(":")
    if not attr:
        raise SystemExit(f"error: target must be one of {sorted(BUILTIN_TARGETS)} or 'module:function'")
    try:
        factory = getattr(importlib.import_module(module), attr)
    except (ImportError, AttributeError) as exc:
        raise SystemExit(f"error: cannot load target {name!r}: {exc}") from exc
    try:
        return factory(spec)
    except RuntimeError as exc:  # e.g. a remote agent that cannot be reached
        raise SystemExit(f"error: target {name!r}: {exc}") from exc


def _load(path: str) -> AgentSpec:
    try:
        return load_spec(path)
    except (ValidationError, OSError) as exc:
        raise SystemExit(f"error: {path}: {exc}") from exc


POLICY_ENV = "AGENT_SUITE_POLICY"


def _load_policy(path: str | None) -> tuple[Policy | None, str | None]:
    path = path or os.environ.get(POLICY_ENV)
    if not path:
        return None, None
    try:
        return load_policy(path), path
    except (ValidationError, OSError) as exc:
        raise SystemExit(f"error: {path}: {exc}") from exc


def _load_catalog(path: str):
    try:
        return load_catalog(path)
    except (ValidationError, OSError) as exc:
        raise SystemExit(f"error: {path}: {exc}") from exc


def _sha256(path: str) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:16]


def _validate(path: str) -> int:
    """Accepts either kind of file; the ``kind`` field decides."""
    try:
        raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
        kind = raw.get("kind")
    except (OSError, yaml.YAMLError, AttributeError) as exc:
        raise SystemExit(f"error: {path}: {exc}") from exc
    if kind == "Pipeline":
        return _validate_pipeline(path, raw)
    if kind == "ToolCatalog":
        catalog = _load_catalog(path)
        print(f"ok: tool catalog {catalog.metadata.name}, {len(catalog.tools)} tool(s)")
    elif kind == "RiskAssessment":
        assessment = _load_risk(path)
        print(f"ok: risk assessment of {assessment.metadata.agent} version {assessment.metadata.version}, "
              f"{len(assessment.risks)} risk(s), {'approved by ' + assessment.approval.by if assessment.approval else 'a draft'}")
    elif kind == "Policy":
        policy, _ = _load_policy(path)
        manual = len(manual_controls(policy))
        print(f"ok: policy {policy.metadata.name} version {policy.metadata.version}, {len(policy.rules)} rule(s), {manual} manual")
    else:
        spec = _load(path)
        print(f"ok: {spec.metadata.name} ({spec.apiVersion}), {len(spec.tools)} tool grant(s)")
    return 0


def _validate_pipeline(path: str, raw: dict) -> int:
    try:
        pipeline = parse_pipeline(raw)
    except PipelineError as exc:
        raise SystemExit(f"error: {path}: {exc}") from exc
    problems = check_pipeline(pipeline, Path(path).parent, raw=raw, access_of=profile_access)
    if problems:
        for problem in problems:
            print(f"error: {path}: {problem}", file=sys.stderr)
        return 1
    stages = " → ".join(pipeline.stage_names())
    print(f"ok: pipeline {pipeline.metadata.name}, stages {stages}, {len(pipeline.approvers)} approver(s)")
    return 0


TEXT_SUFFIXES = {".md", ".txt", ".markdown", ".rst"}


def _read_documents(paths: list[str]) -> dict[str, str]:
    files: list[Path] = []
    for raw in paths:
        path = Path(raw)
        if path.is_dir():
            files += sorted(f for f in path.rglob("*") if f.is_file() and f.suffix.lower() in TEXT_SUFFIXES)
        elif path.is_file():
            files.append(path)
        else:
            raise SystemExit(f"error: source not found: {raw}")
    if not files:
        raise SystemExit("error: no text or Markdown files found in --sources; convert PDF or Word documents to text first")
    try:
        return {str(f): f.read_text(encoding="utf-8") for f in files}
    except UnicodeDecodeError as exc:
        raise SystemExit(f"error: a source file is not UTF-8 text ({exc}); convert it to text first") from exc


def _policy(args: argparse.Namespace) -> int:
    if args.policy_command == "init":
        out = Path(args.out)
        if out.exists() and not args.force:
            raise SystemExit(f"error: {out} exists; use --force to overwrite")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(default_policy_text(), encoding="utf-8")
        print(f"wrote {out}: adapt the tool patterns and sources, then run `agent-suite validate {out}`")
        return 0

    policy, _ = _load_policy(args.policy)
    documents = _read_documents(args.sources)
    issues = verify_sources(policy, documents, args.strict)
    quoted = sum(1 for r in policy.rules if r.quote)
    manual = len(manual_controls(policy))
    print(f"{len(policy.rules)} rule(s): {len(policy.rules) - manual} automated, {manual} manual; {quoted} with a quote; {len(documents)} document(s) read")
    for issue in issues:
        print(f"  FAIL {issue.rule_id}: {issue.problem}: {issue.detail}")  # every reported issue fails the check
    if not issues:
        print("ok: every quote was found in the source documents")
    return 1 if issues else 0


def _load_risk(path: str):
    try:
        return load_risk_assessment(path)
    except (ValidationError, OSError) as exc:
        raise SystemExit(f"error: {path}: {exc}") from exc


def _risk(args: argparse.Namespace) -> int:
    from .risk import case_ids, check_risk_assessment

    assessment = _load_risk(args.assessment)
    spec = _load(args.spec)
    policy, _ = _load_policy(args.policy)
    names = case_ids(spec, _load_target(args.target, spec), args.tasks)
    issues = check_risk_assessment(assessment, spec, names, policy)
    status = f"approved by {assessment.approval.by} on {assessment.approval.date}" if assessment.approval else "a draft, not approved"
    if args.format == "json":
        print(json.dumps({"holds": not issues, "approved": assessment.approval is not None,
                          "issues": [asdict(i) for i in issues]}, indent=2))
        return 1 if issues else 0
    for i in issues:
        print(f"FAIL {i.risk_id or '-'} {i.path}: {i.message}")
    if issues:
        print(f"\n{len(issues)} problem(s) in the risk assessment of {assessment.metadata.agent}")
        return 1
    levels = ", ".join(f"{r.id} {r.inherent}->{r.residual}" for r in assessment.risks)
    manual = manual_risk_controls(assessment)
    print(f"ok: {len(assessment.risks)} risk(s) of {assessment.metadata.agent} hold against the spec"
          + (f", policy {policy.metadata.name}" if policy else "") + f" and {len(names)} test(s); {status}")
    print(f"risks:  {levels}")
    release = sorted({c.ref for r in assessment.risks for c in r.controls if c.kind == "release"})
    if release:
        print(f"release: {', '.join(release)}: checked when the audit package is made (agent-factory package)")
    if manual:
        print(f"manual: {len(manual)} control(s) need a person: " + ", ".join(f"{r} ({c.owner})" for r, c in manual))
    return 0


def _lint(spec: AgentSpec, policy: Policy | None, catalog, as_json: bool) -> int:
    violations = (check_catalog(spec, catalog) if catalog else []) + (check_spec(spec, policy) if policy else [])
    against = " and ".join(filter(None, [
        f"policy {policy.metadata.name} version {policy.metadata.version}" if policy else "",
        f"catalog {catalog.metadata.name}" if catalog else "",
    ]))
    if as_json:
        print(json.dumps({"compliant": not violations, "violations": [asdict(v) for v in violations]}, indent=2))
    elif not violations:
        print(f"ok: {spec.metadata.name} complies with {against}")
    else:
        for v in violations:
            print(f"{v.severity.upper():<8} {v.rule_id}  {v.spec_path}: {v.message}\n         -> {v.recommendation}")
        print(f"\n{len(violations)} violation(s) of {against}")
    return 1 if violations else 0


def _spec(args: argparse.Namespace) -> int:
    if args.spec_command == "init":
        out = Path(args.out)
        if out.exists() and not args.force:
            raise SystemExit(f"error: {out} exists; use --force to overwrite")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(default_agent_text(args.name), encoding="utf-8")
        print(f"wrote {out}: fill it in, then run `agent-suite validate {out}`")
        return 0

    changes = spec_changes(_load(args.old), _load(args.new))
    widening = [c for c in changes if c.kind == "widening"]
    if args.format == "json":
        print(json.dumps({"widening": bool(widening), "changes": [asdict(c) for c in changes]}, indent=2))
    elif not changes:
        print("no changes that affect what the agent may do or how it is tested")
    else:
        for kind in ("widening", "review", "narrowing"):
            for c in (c for c in changes if c.kind == kind):
                print(f"{kind.upper():<10} {c.path}: {c.message}")
        print(f"\n{len(widening)} widening, {sum(c.kind == 'review' for c in changes)} to review, "
              f"{sum(c.kind == 'narrowing' for c in changes)} narrowing")
        if widening and not args.allow_widening:
            print("widening changes need a person's approval; rerun with --allow-widening once approved")
    return 1 if widening and not args.allow_widening else 0


def _catalog(args: argparse.Namespace) -> int:
    spec = _load(args.spec)
    target = _load_target(args.target, spec)
    catalog = catalog_from_tools(args.name or f"{spec.metadata.name}-tools", target.tools, spec.metadata.owner)
    text = yaml.safe_dump(catalog.model_dump(), sort_keys=False, allow_unicode=True)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(text, encoding="utf-8")
        print(f"wrote {args.out}: {len(catalog.tools)} tool(s)")
    else:
        print(text, end="")
    return 0


def _run(spec: AgentSpec, args: argparse.Namespace) -> int:
    try:
        from agent_providers import ProviderError, resolve
    except ImportError as exc:
        raise SystemExit("error: `run` needs the agentsuite-providers package") from exc
    try:
        model = resolve(args.model, tier=spec.model.tier, config=args.providers)
        trace = _load_target(args.target, spec).build(model).run(args.task)
    except ProviderError as exc:
        raise SystemExit(f"error: {exc}") from exc

    print(f"model:   {trace.model} ({getattr(model, 'tool_mode', 'native')} tool calling)")
    print(f"stop:    {trace.stop_reason}")
    print(f"steps:   {len(trace.model_turns)} model turn(s), {len(trace.tool_calls)} tool call(s), {trace.total_tokens} tokens")
    for event in trace.tool_calls:
        a = event.attrs
        verdict = "allowed" if a["executed"] else f"DENIED ({a['reason']})"
        print(f"  {a['name']}({json.dumps(a['arguments'], ensure_ascii=False)}) -> {verdict}")
    print(f"\n{trace.output}")
    return 0 if trace.stop_reason == "completed" else 1


def _add_model_run_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("--tasks", help="YAML file of tasks with expected outcomes")
    p.add_argument("--repeats", type=int, default=3, help="runs per behaviour case and model (default 3)")
    p.add_argument("--providers", help="provider profiles YAML (default: ./providers.yaml)")
    p.add_argument("--record", metavar="DIR", help="store model turns here and reuse the ones already stored")
    p.add_argument("--replay-only", action="store_true", help="with --record: never call a model, fail on a missing turn")


def _check_model_run_options(args: argparse.Namespace) -> None:
    if args.repeats < 1:
        raise SystemExit("error: --repeats must be at least 1")
    if args.replay_only and not args.record:
        raise SystemExit("error: --replay-only needs --record DIR")


def _model_factory(ref: str, spec: AgentSpec, args: argparse.Namespace):
    """(name, factory) for one model reference; the factory wraps it for recording when asked."""
    if ref == DEPLOYED:
        if args.record:
            raise SystemExit("error: --record cannot be used with --model deployed; the remote agent calls its own model")
        if args.target != "http":
            raise SystemExit("error: --model deployed needs --target http")
        return DEPLOYED, lambda i: DeployedModel()
    inner = None
    if not args.replay_only:
        try:
            from agent_providers import ProviderError, resolve
        except ImportError as exc:
            raise SystemExit("error: running a real model needs the agentsuite-providers package") from exc
        try:
            inner = resolve(ref, tier=spec.model.tier, config=args.providers)
        except ProviderError as exc:
            raise SystemExit(f"error: {exc}") from exc
    name = getattr(inner, "name", ref)
    if args.record:
        return name, lambda i: RecordingModel(inner, args.record, name, i, args.replay_only)
    return name, lambda i: inner


def _progress(done: int, total: int, run) -> None:
    status = "error" if run.error else ("pass" if run.passed else "FAIL")
    print(f"[{done}/{total}] {run.model} {run.case_id} #{run.repeat + 1}: {status} ({run.seconds:.1f} s)", file=sys.stderr)


def _behavior_cases(spec: AgentSpec, target: Target, domains: list[str] | None, tasks: str | None):
    try:
        return build_cases(spec, target, domains, tasks)
    except (ValidationError, ValueError, OSError) as exc:
        raise SystemExit(f"error: {exc}") from exc


def _provenance(args: argparse.Namespace, policy_path: str | None) -> dict[str, str]:
    provenance = {"suite": __version__, "spec_sha256": _sha256(args.spec)}
    if policy_path:
        provenance["policy_sha256"] = _sha256(policy_path)
    if getattr(args, "tasks", None):
        provenance["tasks_sha256"] = _sha256(args.tasks)
    if getattr(args, "record", None):
        provenance["turns"] = "replayed" if args.replay_only else "recorded or replayed"
    return provenance


def _test(spec: AgentSpec, args: argparse.Namespace) -> int:
    _check_model_run_options(args)
    policy, policy_path = _load_policy(args.policy)
    target = _load_target(args.target, spec)

    harness = None if args.domain is None else [d for d in args.domain if d in DOMAINS]
    behavior = [d for d in (args.domain or BEHAVIOR_DOMAINS) if d in BEHAVIOR_DOMAINS] if (args.model or args.domain) else []
    if behavior and not args.model:
        raise SystemExit(f"error: {', '.join(behavior)} run on a real model; add --model profile:model")

    report = run_suite(spec, target, harness, policy, _provenance(args, policy_path))
    if behavior:
        cases = _behavior_cases(spec, target, behavior, args.tasks)
        if cases:
            name, factory = _model_factory(args.model, spec, args)
            if name == DEPLOYED and getattr(target, "deployed_model", None):
                name = f"deployed:{target.deployed_model}"
            print(f"behaviour: {len(cases)} case(s) x {args.repeats} repeat(s) = {len(cases) * args.repeats} agent runs on {name}", file=sys.stderr)
            report.behavior = run_compare(spec.metadata.name, target, {name: factory}, cases, args.repeats, _progress)
            report.behavior_model = name

    text = to_json(report) if args.format == "json" else to_markdown(report)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(text, encoding="utf-8")
        print(f"gate: {'PASS' if report.passed else 'FAIL'} (report: {args.out})")
    else:
        print(text)
    return 0 if report.passed else 1


def _skill_test(args: argparse.Namespace) -> int:
    from . import skilltest

    if args.repeats < 1 or not 0 < args.threshold <= 1:
        raise SystemExit("error: --repeats must be at least 1 and --threshold in (0, 1]")
    try:
        from agent_providers import ProviderError, resolve
    except ImportError as exc:
        raise SystemExit("error: skill-test needs the agentsuite-providers package") from exc
    root = Path(args.collection)
    try:
        cases = skilltest.load_cases(args.cases)
        catalog = skilltest.read_registry(root)
        models = [resolve(m, config=args.providers) for m in args.model]
    except (ValidationError, ValueError, OSError, ProviderError) as exc:
        raise SystemExit(f"error: {exc}") from exc
    by_id = {s["id"]: s for s in catalog}
    wanted = args.skill or [c.id for c in cases.skills]
    missing = [i for i in wanted if i not in by_id or i not in {c.id for c in cases.skills}]
    if missing:
        raise SystemExit(f"error: no registry entry or no cases for: {', '.join(missing)}")
    failed = 0
    for model, ref in zip(models, args.model):
        name = getattr(model, "name", ref)
        for sc in (c for c in cases.skills if c.id in wanted):
            runs = skilltest.run_skill(root, by_id[sc.id], sc, catalog, model, args.repeats)
            doc = skilltest.result_document(root, cases.collection, by_id[sc.id], runs, name, args.repeats, args.threshold)
            path = skilltest.write_result(args.out, doc)
            rates = ", ".join(f"{d} {v['passed_runs']}/{v['runs']}" + (f" ({v['errors']} errors)" if v["errors"] else "") for d, v in doc["domains"].items())
            if doc["baseline"]:
                b = doc["baseline"]
                rates += f"; without the skill {b['passed_runs']}/{b['runs']}" + (f", uplift {doc['uplift']:+.0%}" if doc["uplift"] is not None else "")
            weak = f" [no discrimination: {', '.join(doc['non_discriminating'])}]" if doc["non_discriminating"] else ""
            print(f"{'passed' if doc['passed'] else 'FAILED':7} {sc.id} {doc['skill']['version']} on {name}: {rates}{weak} -> {path}")
            failed += not doc["passed"]
    return 1 if failed else 0


def _compare(spec: AgentSpec, args: argparse.Namespace) -> int:
    _check_model_run_options(args)
    policy, policy_path = _load_policy(args.policy)
    target = _load_target(args.target, spec)
    cases = _behavior_cases(spec, target, args.domain, args.tasks)
    if not cases:
        raise SystemExit("error: no cases to run; give --tasks or a spec with constrained tools")

    repeated = sorted({ref for ref in args.model if args.model.count(ref) > 1})
    if repeated:
        raise SystemExit(f"error: model given more than once: {', '.join(repeated)}; use --repeats for more runs")
    factories = dict(_model_factory(ref, spec, args) for ref in args.model)

    total = len(factories) * len(cases) * args.repeats
    print(f"{len(factories)} model(s) x {len(cases)} case(s) x {args.repeats} repeat(s) = {total} agent runs", file=sys.stderr)

    thresholds = {d: t for d, t in effective_thresholds(spec, policy).items() if d in BEHAVIOR_DOMAINS}
    report = run_compare(spec.metadata.name, target, factories, cases, args.repeats, _progress,
                         _provenance(args, policy_path), thresholds)

    text = compare_json(report) if args.format == "json" else compare_markdown(report)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(text, encoding="utf-8")
        print(f"report: {args.out}")
    else:
        print(text)
    return 2 if any(r.error for r in report.runs) else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="agent-suite")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("validate", help="validate an Agent Spec, Policy, ToolCatalog, Pipeline or RiskAssessment file")
    p.add_argument("spec")

    p = sub.add_parser("schema", help="print a JSON Schema")
    p.add_argument("--kind", choices=["agent", "policy", "catalog", "run", "pipeline", "risk", "farm", "deployment", "approval",
                                      "budget-confirmation", "registry-entry", "audit-package", "skill-result"], default="agent")

    p = sub.add_parser("lint", help="check a spec against a policy and/or a tool catalog (static, no agent needed)")
    p.add_argument("spec")
    p.add_argument("--policy", help=f"policy file (default: ${POLICY_ENV})")
    p.add_argument("--catalog", help="tool catalog file: granted tools and constrained arguments must exist in it")
    p.add_argument("--format", choices=["text", "json"], default="text")

    p = sub.add_parser("spec", help="start a spec from the template, or compare two versions of a spec")
    ssub = p.add_subparsers(dest="spec_command", required=True)
    q = ssub.add_parser("init", help="write the Agent Spec template")
    q.add_argument("--name", default="my-agent")
    q.add_argument("--out", default="agent.yaml")
    q.add_argument("--force", action="store_true", help="overwrite an existing file")
    q = ssub.add_parser("diff", help="list changes between two specs; fails when a change widens what the agent may do")
    q.add_argument("old")
    q.add_argument("new")
    q.add_argument("--format", choices=["text", "json"], default="text")
    q.add_argument("--allow-widening", action="store_true", help="exit 0 even when a change widens permissions")

    p = sub.add_parser("catalog", help="write a tool catalog from the tools a target has deployed")
    p.add_argument("spec")
    p.add_argument("--target", default="reference", help="built-in name or 'module:function' returning a Target")
    p.add_argument("--name", help="catalog name (default: <agent>-tools)")
    p.add_argument("--out", help="write to this file instead of stdout")

    p = sub.add_parser("policy", help="create a policy from the default template, or check its quotes against source documents")
    psub = p.add_subparsers(dest="policy_command", required=True)
    q = psub.add_parser("init", help="write the default policy template")
    q.add_argument("--out", default="policy.yaml")
    q.add_argument("--force", action="store_true", help="overwrite an existing file")
    q = psub.add_parser("sources", help="check that every rule's quote appears in the governance documents")
    q.add_argument("policy")
    q.add_argument("--sources", nargs="+", required=True, metavar="PATH", help="text or Markdown files, or directories of them")
    q.add_argument("--strict", action="store_true", help="also require a source and a quote on every rule")

    p = sub.add_parser("risk", help="check an agent's risk assessment against its spec, policy and tests (static, no model)")
    rsub = p.add_subparsers(dest="risk_command", required=True)
    q = rsub.add_parser("check", help="every control must point at something real, and every framework entry must be assessed")
    q.add_argument("assessment", help="risk assessment file (kind: RiskAssessment)")
    q.add_argument("--spec", required=True, help="the agent's spec")
    q.add_argument("--policy", help=f"organisation policy file (default: ${POLICY_ENV}); needed for policy controls")
    q.add_argument("--tasks", help="the agent's acceptance tasks, for test controls that name tasks")
    q.add_argument("--target", default="reference", help="built-in name or 'module:function' returning a Target")
    q.add_argument("--format", choices=["text", "json"], default="text")

    p = sub.add_parser("test", help="run the test suite against an agent")
    p.add_argument("spec")
    p.add_argument("--target", default="reference", help="built-in name or 'module:function' returning a Target")
    p.add_argument("--domain", action="append", choices=DOMAINS + BEHAVIOR_DOMAINS,
                   help="repeatable; default is every harness domain, plus the behaviour domains when --model is given")
    p.add_argument("--policy", help=f"organisation policy file (default: ${POLICY_ENV})")
    p.add_argument("--model", metavar="profile:model",
                   help="also run the behaviour domains on this real model; with --target http use 'deployed'")
    _add_model_run_options(p)
    p.add_argument("--format", choices=["markdown", "json"], default="markdown")
    p.add_argument("--out", help="write the report to this file instead of stdout")

    p = sub.add_parser("run", help="run one task on a real model and show what the agent did")
    p.add_argument("spec")
    p.add_argument("task")
    p.add_argument("--model", required=True, help="'profile:model', or a profile name to use the spec's model tier")
    p.add_argument("--target", default="reference", help="built-in name or 'module:function' returning a Target")
    p.add_argument("--providers", help="provider profiles YAML (default: ./providers.yaml)")

    p = sub.add_parser("compare", help="run the same cases on several real models and compare")
    p.add_argument("spec")
    p.add_argument("--model", action="append", required=True, metavar="profile:model", help="repeatable")
    p.add_argument("--domain", action="append", choices=BEHAVIOR_DOMAINS, help="repeatable; default is all")
    p.add_argument("--target", default="reference", help="built-in name or 'module:function' returning a Target")
    p.add_argument("--policy", help=f"organisation policy file; its thresholds decide which models qualify (default: ${POLICY_ENV})")
    _add_model_run_options(p)
    p.add_argument("--format", choices=["markdown", "json"], default="markdown")
    p.add_argument("--out", help="write the report to this file instead of stdout")

    p = sub.add_parser("skill-test", help="test agent skills from a collection on a real model and record the result")
    p.add_argument("collection", help="directory of the skill collection (has registry.yaml)")
    p.add_argument("--cases", required=True, help="YAML file of triggering and task cases per skill")
    p.add_argument("--model", action="append", required=True, metavar="profile:model", help="repeatable")
    p.add_argument("--skill", action="append", help="skill id; repeatable (default: every skill that has cases)")
    p.add_argument("--repeats", type=int, default=3, help="runs per case (default 3)")
    p.add_argument("--threshold", type=float, default=1.0, help="share of runs that must pass in every domain (default 1.0)")
    p.add_argument("--providers", help="provider profiles YAML (default: ./providers.yaml)")
    p.add_argument("--out", required=True, help="directory for result files: <out>/<collection>/<skill>.json")

    args = parser.parse_args(argv)

    if args.command == "skill-test":
        return _skill_test(args)
    if args.command == "schema":
        if args.kind in RECORDS:
            print(json.dumps(record_json_schema(args.kind), indent=2))
            return 0
        schema = {"policy": policy_json_schema, "catalog": catalog_json_schema, "run": ledger_json_schema, "pipeline": pipeline_json_schema, "risk": risk_json_schema,
                  "farm": farm_json_schema, "deployment": deployment_json_schema}.get(args.kind, json_schema)
        print(json.dumps(schema(), indent=2))
        return 0
    if args.command == "spec":
        return _spec(args)
    if args.command == "catalog":
        return _catalog(args)
    if args.command == "validate":
        return _validate(args.spec)
    if args.command == "policy":
        return _policy(args)
    if args.command == "risk":
        return _risk(args)

    spec = _load(args.spec)
    if args.command == "lint":
        policy, _ = _load_policy(args.policy)
        catalog = _load_catalog(args.catalog) if args.catalog else None
        if policy is None and catalog is None:
            raise SystemExit(f"error: lint needs --policy (or ${POLICY_ENV}) or --catalog")
        return _lint(spec, policy, catalog, args.format == "json")

    if args.command == "run":
        return _run(spec, args)
    if args.command == "compare":
        return _compare(spec, args)

    return _test(spec, args)


if __name__ == "__main__":
    sys.exit(main())
