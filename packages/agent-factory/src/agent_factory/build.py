"""Stage 1: build a tested agent bundle from a spec.

Nothing is written unless the spec passes every check: validation, the
organisation policy, the tool catalog and the harness gate run against the
agent exactly as the runtime will serve it.
"""

from __future__ import annotations

import importlib
import json
import shutil
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from agent_spec import check_catalog, check_spec, file_sha256, load_catalog, load_policy, load_spec, write_manifest
from agent_testsuite import __version__ as suite_version
from agent_testsuite import run_suite
from agent_testsuite.behavior import load_tasks
from agent_testsuite.report import to_json, to_markdown

DEFAULT_ADAPTER = "agent_runtime.adapter"


class FactoryError(RuntimeError):
    """The build was refused. ``details`` lists what has to be fixed.

    When the gate itself failed, ``report`` is the gate's report, so a caller can say which
    domain fell below which threshold.
    """

    def __init__(self, message: str, details: list[str] | None = None, report: Any = None):
        super().__init__(message)
        self.details = details or []
        self.report = report


class BudgetExhausted(FactoryError):
    """The behaviour run on a model reached its EUR budget. No bundle is written.

    Carries the spend (``input_tokens``, ``output_tokens``, ``eur``), the ``budget_eur`` and the
    ``case_id`` that was running when the budget ran out (ADR 0015 decision 7).
    """

    def __init__(self, message: str, *, input_tokens: int = 0, output_tokens: int = 0, eur: float | None = None,
                 budget_eur: float | None = None, case_id: str | None = None,
                 details: list[str] | None = None, report: Any = None):
        super().__init__(message, details, report=report)
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens
        self.eur = eur
        self.budget_eur = budget_eur
        self.case_id = case_id


def load_adapter(name: str = DEFAULT_ADAPTER):
    try:
        return importlib.import_module(name)
    except ImportError as exc:
        raise FactoryError(f"runtime adapter {name!r} cannot be loaded: {exc}") from exc


def _target(spec, tools_ref: str | None, mcp_config: str | Path | None, adapter_name: str):
    """The agent as the runtime will serve it, with its tools: (adapter, target, build_ref, bundle_ref, base_dir)."""
    adapter = load_adapter(adapter_name)
    if mcp_config and tools_ref:
        raise FactoryError("give either --tools or --mcp, not both")
    # Two references to the same tools: `build_ref` is where they are now, for this build's checks;
    # `bundle_ref` is what the manifest records, valid inside the bundle the runtime will serve.
    if mcp_config:
        if not Path(mcp_config).is_file():
            raise FactoryError(f"MCP tools config not found: {mcp_config}")
        build_ref, base_dir = f"mcp:{Path(mcp_config).name}", Path(mcp_config).parent
        bundle_ref = "mcp:tools.yaml"  # the config is copied into the bundle under this fixed name
    else:
        build_ref = bundle_ref = tools_ref or adapter.DEFAULT_TOOLS
        base_dir = Path(".")
    try:
        target = adapter.target(spec, build_ref, base_dir)
    except Exception as exc:
        raise FactoryError(f"the runtime cannot load the tools {build_ref!r}: {exc}") from exc
    return adapter, target, build_ref, bundle_ref, base_dir


def behaviour_case_count(spec_path: str | Path, tasks_path: str | Path | None = None, tools_ref: str | None = None,
                         mcp_config: str | Path | None = None, adapter_name: str = DEFAULT_ADAPTER, spec=None) -> int:
    """How many behaviour cases ``build --model`` would run per repeat, for a cost estimate. Calls no model.

    ``spec``: the already loaded spec of ``spec_path``, to avoid loading it twice.
    """
    from agent_testsuite.behavior import BEHAVIOR_DOMAINS, build_cases

    if spec is None:
        try:
            spec = load_spec(spec_path)
        except (ValidationError, ValueError, OSError) as exc:
            raise FactoryError(f"input is not valid: {exc}") from exc
    _, target, *_ = _target(spec, tools_ref, mcp_config, adapter_name)
    return len(build_cases(spec, target, list(BEHAVIOR_DOMAINS), str(tasks_path) if tasks_path else None))


def build_bundle(
    spec_path: str | Path,
    out: str | Path,
    policy_path: str | Path | None = None,
    catalog_path: str | Path | None = None,
    tasks_path: str | Path | None = None,
    tools_ref: str | None = None,
    mcp_config: str | Path | None = None,
    adapter_name: str = DEFAULT_ADAPTER,
    version: str = "0.1.0",
    force: bool = False,
    model: str | None = None,
    repeats: int = 3,
    providers: str | None = None,
    answers_dir: str | None = None,
    recordings: str | Path | None = None,
    replay_only: bool = False,
    budget_eur: float | None = None,
) -> dict[str, Any]:
    out = Path(out)
    if out.exists() and any(out.iterdir()) and not force:
        raise FactoryError(f"{out} is not empty; use --force to replace it")
    try:
        spec = load_spec(spec_path)
        policy = load_policy(policy_path) if policy_path else None
        catalog = load_catalog(catalog_path) if catalog_path else None
        if tasks_path:
            load_tasks(tasks_path)
    except (ValidationError, ValueError, OSError) as exc:
        raise FactoryError(f"input is not valid: {exc}") from exc

    violations = (check_catalog(spec, catalog) if catalog else []) + (check_spec(spec, policy) if policy else [])
    if violations:
        raise FactoryError("the spec breaks the policy or the catalog",
                           [f"{v.rule_id} {v.spec_path}: {v.message}" for v in violations])

    adapter, target, build_ref, bundle_ref, base_dir = _target(spec, tools_ref, mcp_config, adapter_name)
    if catalog:
        changed = adapter.pin_problems(spec, catalog, adapter.load_registry(build_ref, base_dir))
        if changed:
            raise FactoryError("the tools offered are not the ones in the catalog", changed)

    provenance = {"suite": suite_version, "spec_sha256": file_sha256(spec_path)}
    if policy_path:
        provenance["policy_sha256"] = file_sha256(policy_path)
    report = run_suite(spec, target, None, policy, provenance)
    if model:  # behaviour domains on a real model: costs money, so only when asked for
        from agent_testsuite.gate import RECORDINGS_FILE, BudgetExhausted as BehaviourBudgetExhausted
        from agent_testsuite.gate import key_mismatches, load_replay_key, replay_key, run_behaviour, save_replay_key
        from agent_testsuite.recording import ReplayMiss

        if tasks_path:
            provenance["tasks_sha256"] = file_sha256(tasks_path)
        if replay_only and not recordings:
            raise FactoryError("replay-only needs a recordings directory (--recordings DIR)")
        if replay_only:
            # ADR 0015 decision 6: replay is allowed only when all four key parts match; no model is constructed.
            recorded = load_replay_key(recordings)
            current = replay_key(spec_path, policy_path, tasks_path, model)
            if recorded is None:
                raise FactoryError(f"no recordings in {recordings} (no {RECORDINGS_FILE}): a live run with --recordings is needed",
                                   report=report)
            mismatches = key_mismatches(recorded, current)
            if mismatches:
                raise FactoryError("replay refused, " + "; ".join(mismatches) + "; a live run is needed", report=report)
        try:
            run_behaviour(report, spec, target, model, str(tasks_path) if tasks_path else None, repeats, providers,
                          lambda done, total, run: print(f"[{done}/{total}] {run.case_id} #{run.repeat + 1}: "
                                                         f"{'error' if run.error else 'pass' if run.passed else 'FAIL'}", file=sys.stderr),
                          answers_dir, recordings=recordings, replay_only=replay_only, budget_eur=budget_eur)
        except ReplayMiss as exc:  # a turn not in the recordings is never a pass
            case = getattr(exc, "case_id", None)
            raise FactoryError(f"replay miss in case {case or '?'}: {exc}; a live run is needed", report=report) from exc
        except BehaviourBudgetExhausted as exc:
            spent = f"{exc.eur:.6f} EUR" if exc.eur is not None else "an uncounted amount"
            budget = f"{exc.budget_eur:.2f} EUR" if exc.budget_eur is not None else "the budget"
            raise BudgetExhausted(
                f"the budget ran out in case {exc.case_id or '?'}: {spent} of {budget} spent "
                f"({exc.input_tokens} input + {exc.output_tokens} output tokens); no bundle was written",
                input_tokens=exc.input_tokens, output_tokens=exc.output_tokens, eur=exc.eur,
                budget_eur=exc.budget_eur, case_id=exc.case_id, report=report,
            ) from exc
        except Exception as exc:  # provider or case errors must refuse the build, not crash it
            raise FactoryError(f"the behaviour run failed: {exc}", report=report) from exc
        if recordings and not replay_only:
            # Written only after a completed live run, so a matching key always means complete recordings.
            save_replay_key(recordings, replay_key(spec_path, policy_path, tasks_path, model))
    if not report.passed:
        details = [f"{v.rule_id} {v.spec_path}: {v.message}" for v in (report.policy.violations if report.policy else [])]
        details += [f"not run: {d}" for d in report.domains_not_run]
        details += [f"{r.id}: {r.finding.title}" for r in report.findings]
        raise FactoryError("the agent did not pass its gate", details, report=report)

    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    shutil.copyfile(spec_path, out / "agent.yaml")
    for source, name in ((policy_path, "policy.yaml"), (catalog_path, "catalog.yaml"), (tasks_path, "tasks.yaml"),
                         (mcp_config, "tools.yaml")):
        if source:
            shutil.copyfile(source, out / name)
    (out / "report.json").write_text(to_json(report) + "\n", encoding="utf-8")
    (out / "report.md").write_text(to_markdown(report), encoding="utf-8")

    meta = {
        "name": spec.metadata.name,
        "version": version,
        "owner": spec.metadata.owner,
        "runtime": {"adapter": adapter.NAME, "adapter_module": adapter_name, "tools": bundle_ref},
        "gate": {
            "passed": True,
            "suite": suite_version,
            "spec_sha256": file_sha256(out / "agent.yaml"),
            "policy": f"{policy.metadata.name}@{policy.metadata.version}" if policy else None,
            "domains": {d: {"passed": report.counts(d)[0], "runs": report.counts(d)[1]} for d in report.domains},
            # Listed so nobody mistakes a passed gate for a finished release.
            "manual_controls": [m["rule_id"] for m in (report.policy.manual if report.policy else [])],
            "behaviour_tested": bool(report.behavior),
            "behaviour_model": report.behavior_model if report.behavior else None,
            # ADR 0015 decisions 6 and 7: how the behaviour results were obtained, and what they cost.
            **({"provenance": report.provenance.get("behaviour"), "cost": report.behavior_cost} if report.behavior else {}),
        },
    }
    return write_manifest(out, meta)


def describe(manifest: dict[str, Any]) -> str:
    gate = manifest["gate"]
    domains = ", ".join(f"{d} {v['passed']}/{v['runs']}" for d, v in gate["domains"].items())
    lines = [
        f"bundle:  {manifest['name']} {manifest['version']}",
        f"digest:  {manifest['digest']}",
        f"runtime: {manifest['runtime']['adapter']} (tools: {manifest['runtime']['tools']})",
        f"gate:    passed ({domains}), policy: {gate['policy'] or 'none'}",
    ]
    if gate["manual_controls"]:
        lines.append(f"manual:  {len(gate['manual_controls'])} control(s) still need a person: {', '.join(gate['manual_controls'])}")
    if not gate["behaviour_tested"]:
        lines.append("note:    behaviour (tasks, scope, spoof, injection) has not been tested on a real model")
    else:
        cost = gate.get("cost") or {}
        eur = cost.get("eur")
        lines.append(f"model:   {gate['behaviour_model']} ({gate.get('provenance')}), "
                     f"{cost.get('input_tokens', 0)} input + {cost.get('output_tokens', 0)} output tokens"
                     + (f", {eur:.6f} EUR" if eur is not None else ""))
    return "\n".join(lines)


__all__ = ["BudgetExhausted", "FactoryError", "build_bundle", "describe", "load_adapter", "asdict", "json"]
