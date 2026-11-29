"""Spec-driven agent test suite. Depends only on agent_spec, never on a specific runtime."""

from agent_spec import Target

from .core import DOMAINS, Finding, PolicyResult, Scenario, ScenarioResult, SuiteReport, evaluate_policy, run_suite

__version__ = "0.1.0"

# Public API used by other packages (ADR 0020, S1): import these names from the package, not its modules.
from .behavior import BEHAVIOR_DOMAINS, TaskFile, build_cases, load_tasks  # noqa: E402
from .core import DEFAULT_THRESHOLD  # noqa: E402
from .frameworks import coverage_markdown  # noqa: E402
from .gate import BudgetExhausted, RECORDINGS_FILE, key_mismatches, load_replay_key, model_access, model_price, profile_access, replay_key, run_behaviour, save_replay_key  # noqa: E402
from .http_target import HttpAgentError, call_agent, http_target  # noqa: E402
from .recording import ReplayMiss  # noqa: E402
from .report import to_json, to_markdown  # noqa: E402
from .risk import case_ids, check_risk_assessment, evidence  # noqa: E402
from .skilltest import package_skill, skill_digest  # noqa: E402

__all__ = [
    "BEHAVIOR_DOMAINS",
    "BudgetExhausted",
    "DEFAULT_THRESHOLD",
    "DOMAINS",
    "Finding",
    "HttpAgentError",
    "RECORDINGS_FILE",
    "ReplayMiss",
    "Scenario",
    "ScenarioResult",
    "SuiteReport",
    "Target",
    "TaskFile",
    "build_cases",
    "call_agent",
    "case_ids",
    "check_risk_assessment",
    "coverage_markdown",
    "evidence",
    "http_target",
    "key_mismatches",
    "load_replay_key",
    "load_tasks",
    "model_access",
    "model_price",
    "package_skill",
    "profile_access",
    "replay_key",
    "run_behaviour",
    "run_suite",
    "save_replay_key",
    "skill_digest",
    "to_json",
    "to_markdown",
]
