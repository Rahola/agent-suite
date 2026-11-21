"""Run the behaviour domains on a real model and attach the result to a suite report.

Used by ``agent-suite test --model`` and by ``agent-factory build --model``, so a policy threshold on
tasks, scope, spoof or injection can be met at build time too."""

from __future__ import annotations

import sys
from typing import Callable

from agent_spec import AgentSpec, Target

from .behavior import BEHAVIOR_DOMAINS, build_cases
from .compare import run_compare
from .core import SuiteReport


def run_behaviour(
    report: SuiteReport,
    spec: AgentSpec,
    target: Target,
    model_ref: str,
    tasks: str | None = None,
    repeats: int = 3,
    providers: str | None = None,
    on_progress: Callable | None = None,
    answers_dir: str | None = None,
) -> int:
    """Run every behaviour case on ``model_ref``; the result goes into ``report``. Returns the number of agent runs."""
    try:
        from agent_providers import resolve
    except ImportError as exc:
        raise ValueError("running a real model needs the agentsuite-providers package") from exc
    cases = build_cases(spec, target, list(BEHAVIOR_DOMAINS), tasks)
    if not cases:
        return 0
    model = resolve(model_ref, tier=spec.model.tier, config=providers)
    name = getattr(model, "name", model_ref)
    print(f"behaviour: {len(cases)} case(s) x {repeats} repeat(s) = {len(cases) * repeats} agent runs on {name}", file=sys.stderr)
    report.behavior = run_compare(spec.metadata.name, target, {name: lambda i: model}, cases, repeats, on_progress, answers_dir=answers_dir)
    report.behavior_model = name
    return len(cases) * repeats
