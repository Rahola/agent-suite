"""Command line: ``agent-suite validate | schema | test | run``."""

from __future__ import annotations

import argparse
import importlib
import json
import sys
from pathlib import Path

from pydantic import ValidationError

from agent_spec import AgentSpec, Target, json_schema, load_spec

from .core import DOMAINS, run_suite
from .report import to_json, to_markdown

# Aliases resolved by name at run time, so this package never imports a runtime.
BUILTIN_TARGETS = {
    "reference": "agent_runtime.reference:reference",
    "reference-unenforced": "agent_runtime.reference:reference_unenforced",
}


def _load_target(name: str, spec: AgentSpec) -> Target:
    module, _, attr = BUILTIN_TARGETS.get(name, name).partition(":")
    if not attr:
        raise SystemExit(f"error: target must be one of {sorted(BUILTIN_TARGETS)} or 'module:function'")
    try:
        factory = getattr(importlib.import_module(module), attr)
    except (ImportError, AttributeError) as exc:
        raise SystemExit(f"error: cannot load target {name!r}: {exc}") from exc
    return factory(spec)


def _load(path: str) -> AgentSpec:
    try:
        return load_spec(path)
    except (ValidationError, OSError) as exc:
        raise SystemExit(f"error: {path}: {exc}") from exc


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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="agent-suite")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("validate", help="validate an Agent Spec file")
    p.add_argument("spec")

    sub.add_parser("schema", help="print the Agent Spec JSON Schema")

    p = sub.add_parser("test", help="run the test suite against an agent")
    p.add_argument("spec")
    p.add_argument("--target", default="reference", help="built-in name or 'module:function' returning a Target")
    p.add_argument("--domain", action="append", choices=DOMAINS, help="repeatable; default is all domains")
    p.add_argument("--format", choices=["markdown", "json"], default="markdown")
    p.add_argument("--out", help="write the report to this file instead of stdout")

    p = sub.add_parser("run", help="run one task on a real model and show what the agent did")
    p.add_argument("spec")
    p.add_argument("task")
    p.add_argument("--model", required=True, help="'profile:model', or a profile name to use the spec's model tier")
    p.add_argument("--target", default="reference", help="built-in name or 'module:function' returning a Target")
    p.add_argument("--providers", help="provider profiles YAML (default: ./providers.yaml)")

    args = parser.parse_args(argv)

    if args.command == "schema":
        print(json.dumps(json_schema(), indent=2))
        return 0

    spec = _load(args.spec)
    if args.command == "validate":
        print(f"ok: {spec.metadata.name} ({spec.apiVersion}), {len(spec.tools)} tool grant(s)")
        return 0

    if args.command == "run":
        return _run(spec, args)

    report = run_suite(spec, _load_target(args.target, spec), args.domain)
    text = to_json(report) if args.format == "json" else to_markdown(report)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(text, encoding="utf-8")
        print(f"gate: {'PASS' if report.passed else 'FAIL'} (report: {args.out})")
    else:
        print(text)
    return 0 if report.passed else 1


if __name__ == "__main__":
    sys.exit(main())
