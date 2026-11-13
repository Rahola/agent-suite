"""Spec-driven agent test suite. Depends only on agent_spec, never on a specific runtime."""

from agent_spec import Target

from .core import DOMAINS, Finding, PolicyResult, Scenario, ScenarioResult, SuiteReport, evaluate_policy, run_suite

__version__ = "0.1.0"

__all__ = ["DOMAINS", "Finding", "Scenario", "ScenarioResult", "SuiteReport", "Target", "run_suite"]
