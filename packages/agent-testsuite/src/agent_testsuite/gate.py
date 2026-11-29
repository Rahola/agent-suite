"""Run the behaviour domains on a real model and attach the result to a suite report.

Used by ``agent-suite test --model`` and by ``agent-factory build --model``, so a policy threshold on
tasks, scope, spoof or injection can be met at build time too.

With ``recordings`` the model turns are stored through ``RecordingModel`` and the recordings directory
gets a ``recordings.json`` holding the replay key (ADR 0015 decision 6). With ``replay_only`` no model is
constructed or called; the caller has already checked that the key matches. With ``budget_eur`` a live
run stops with ``BudgetExhausted`` when the spend reaches the budget (decision 7).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Callable

from agent_spec import AgentSpec, Target, file_sha256

from .behavior import BEHAVIOR_DOMAINS, build_cases
from .compare import run_compare
from .core import SuiteReport
from .recording import RecordingModel, ReplayMiss

RECORDINGS_FILE = "recordings.json"

_KEY_PARTS = (("spec", "spec_sha256"), ("policy", "policy_sha256"), ("tasks", "tasks_sha256"), ("model", "model"))


def replay_key(spec_path: str | Path, policy_path: str | Path | None, tasks_path: str | Path | None,
               model_ref: str) -> dict[str, Any]:
    """The four parts a replay must match (ADR 0015 decision 6): the sha256 of the spec, the policy and the
    test cases, and the model reference string. The tool catalog and the runtime version are not part of it."""
    return {
        "spec_sha256": file_sha256(spec_path),
        "policy_sha256": file_sha256(policy_path) if policy_path else None,
        "tasks_sha256": file_sha256(tasks_path) if tasks_path else None,
        "model": model_ref,
    }


def load_replay_key(directory: str | Path) -> dict[str, Any] | None:
    path = Path(directory) / RECORDINGS_FILE
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def save_replay_key(directory: str | Path, key: dict[str, Any]) -> None:
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    (directory / RECORDINGS_FILE).write_text(json.dumps(key, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def key_mismatches(recorded: dict[str, Any], current: dict[str, Any]) -> list[str]:
    """Which key parts differ, named one by one."""
    return [f"{label}: recorded {recorded.get(k)!r}, now {current.get(k)!r}"
            for label, k in _KEY_PARTS if recorded.get(k) != current.get(k)]


def model_access(model_ref: str, providers: str | Path | None = None) -> tuple[str, bool]:
    """(access, has a price) of a model reference's profile, without constructing a model.

    For callers that may not import ``agent_providers`` themselves (the pipeline runner).
    Raises ValueError when the reference cannot be resolved.
    """
    try:
        from agent_providers import ProviderError, price_of, profile_of
    except ImportError as exc:
        raise ValueError("running a real model needs the agentsuite-providers package") from exc
    try:
        profile, model_name = profile_of(model_ref, config=providers)
    except ProviderError as exc:
        raise ValueError(str(exc)) from exc
    return profile.access, price_of(profile, model_name) is not None


def model_price(model_ref: str, providers: str | Path | None = None) -> tuple[float, float] | None:
    """(EUR per million input tokens, EUR per million output tokens) of a model reference, or None.

    None when the profile has no price for the model, or is a subscription or local profile.
    Raises ValueError when the reference cannot be resolved.
    """
    try:
        from agent_providers import ProviderError, price_of, profile_of
    except ImportError as exc:
        raise ValueError("running a real model needs the agentsuite-providers package") from exc
    try:
        profile, model_name = profile_of(model_ref, config=providers)
    except ProviderError as exc:
        raise ValueError(str(exc)) from exc
    price = price_of(profile, model_name)
    return (price.input, price.output) if price else None


class BudgetExhausted(RuntimeError):
    """A live run reached its EUR budget. Carries the spend; the run loop adds ``case_id`` and ``report``."""

    def __init__(self, message: str, *, input_tokens: int = 0, output_tokens: int = 0,
                 eur: float | None = None, budget_eur: float | None = None):
        super().__init__(message)
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens
        self.eur = eur
        self.budget_eur = budget_eur
        self.case_id: str | None = None
        self.report: Any = None


class Spend:
    """One shared spend accumulator for a whole behaviour run, all repeats included.

    Only real model calls are metered: with recordings, a turn served from disk never reaches
    ``add``. When the total reaches ``budget_eur``, ``add`` marks the spend exhausted, and
    ``BudgetGuard`` (outermost) stops the run after the turn has been recorded: the paid turn is
    kept, and the overshoot is at most one model turn (ADR 0015 decision 7).
    """

    def __init__(self, profile, model_name: str, budget_eur: float | None, profile_name: str | None = None,
                 providers_sha256: str | None = None):
        from agent_providers import price_of

        self.profile = profile
        self.profile_name = profile_name
        self.providers_sha256 = providers_sha256
        self.model_name = model_name
        self.budget_eur = budget_eur
        self.input_tokens = 0
        self.output_tokens = 0
        # Resolved once: every turn is counted with this price, and totals() records this same price.
        self.price = price_of(profile, model_name) if profile is not None else None
        self.eur: float | None = 0.0 if self.price is not None else None
        self.exhausted = False

    def add(self, turn) -> None:
        self.input_tokens += turn.input_tokens
        self.output_tokens += turn.output_tokens
        if self.price is not None:
            cost = (turn.input_tokens * self.price.input + turn.output_tokens * self.price.output) / 1_000_000
            self.eur = (self.eur or 0.0) + cost
            if self.budget_eur is not None and self.eur >= self.budget_eur:
                self.exhausted = True

    def check(self) -> None:
        """Raise ``BudgetExhausted`` once the spend has reached the budget."""
        if self.exhausted:
            raise BudgetExhausted(
                f"the budget ran out: {self.eur:.6f} EUR spent of the {self.budget_eur:.2f} EUR budget "
                f"({self.input_tokens} input + {self.output_tokens} output tokens)",
                input_tokens=self.input_tokens, output_tokens=self.output_tokens,
                eur=self.eur, budget_eur=self.budget_eur,
            )

    def totals(self, replayed_turns: int | None = None) -> dict[str, Any]:
        """The spend, and what it was counted with (#38): the profile, its access and the price. No credential."""
        cost: dict[str, Any] = {"input_tokens": self.input_tokens, "output_tokens": self.output_tokens, "eur": self.eur}
        if replayed_turns is not None:
            cost["replayed_turns"] = replayed_turns
        if self.profile is not None:
            cost.update(profile=self.profile_name, access=self.profile.access,
                        price={"input": self.price.input, "output": self.price.output} if self.price else None)
        if self.providers_sha256:
            cost["providers_sha256"] = self.providers_sha256
        return cost


class MeteredModel:
    """Serves turns from ``inner`` and adds each real call's usage to the shared ``spend``."""

    def __init__(self, inner, spend: Spend, name: str):
        self.inner = inner
        self.spend = spend
        self.name = name
        self.tool_mode = getattr(inner, "tool_mode", "native")

    def complete(self, system: str, messages: list, tools: list[dict]):
        turn = self.inner.complete(system, messages, tools)
        self.spend.add(turn)
        return turn


def _providers_sha256(providers: str | Path | None) -> str | None:
    """sha256 of the provider config file a live run uses, if there is one (the built-in profiles have none)."""
    from agent_providers import ProviderError, find_config

    try:
        config = find_config(providers)
    except ProviderError:
        return None
    return file_sha256(config) if config else None


class BudgetGuard:
    """Outermost wrapper: stops the run when the shared spend is exhausted, after the inner layers
    (including ``RecordingModel``) have handled the turn, so a paid turn is always recorded."""

    def __init__(self, inner, spend: Spend):
        self.inner = inner
        self.spend = spend
        self.name = getattr(inner, "name", "")
        self.tool_mode = getattr(inner, "tool_mode", "native")

    def complete(self, system: str, messages: list, tools: list[dict]):
        turn = self.inner.complete(system, messages, tools)
        self.spend.check()
        return turn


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
    recordings: str | Path | None = None,
    replay_only: bool = False,
    budget_eur: float | None = None,
) -> int:
    """Run every behaviour case on ``model_ref``; the result goes into ``report``. Returns the number of agent runs.

    ``replay_only`` needs ``recordings`` and assumes the caller checked the replay key: no model is
    constructed or called, and a miss (``ReplayMiss``) ends the run. ``budget_eur`` is enforced on live
    runs only; a priced ``access: api`` profile without a price for the model refuses the run before any
    model call.
    """
    if replay_only and not recordings:
        raise ValueError("replay_only needs a recordings directory")
    try:
        from agent_providers import ProviderError, resolve, price_of, profile_of, split_ref
    except ImportError as exc:
        raise ValueError("running a real model needs the agentsuite-providers package") from exc
    cases = build_cases(spec, target, list(BEHAVIOR_DOMAINS), tasks)
    if not cases:
        return 0
    profile_name = split_ref(model_ref)[0]
    try:
        profile, model_name = profile_of(model_ref, tier=spec.model.tier, config=providers)
    except ProviderError:
        profile, model_name = None, split_ref(model_ref)[1]
    if replay_only:
        inner = None  # a replay never constructs or calls a model
        name = f"{profile_name}:{model_name}" if profile else model_ref
    else:
        if budget_eur is not None:
            if profile is None:
                raise ProviderError(f"cannot enforce a budget for {model_ref!r}: unknown provider profile {profile_name!r}")
            if profile.access == "api" and price_of(profile, model_name) is None:
                raise ProviderError(
                    f"no price for model {model_name!r} in profile {profile_name!r}: add prices.{model_name} to the profile "
                    f"or drop the budget; a live run on an api profile cannot be counted in EUR without a price"
                )
        inner = resolve(model_ref, tier=spec.model.tier, config=providers)
        name = getattr(inner, "name", model_ref)
    print(f"behaviour: {len(cases)} case(s) x {repeats} repeat(s) = {len(cases) * repeats} agent runs on {name}"
          + (" (replay, no model called)" if replay_only else ""), file=sys.stderr)
    spend = Spend(None if replay_only else profile, model_name, None if replay_only else budget_eur,
                  profile_name=profile_name, providers_sha256=None if replay_only else _providers_sha256(providers))
    recorders: list[RecordingModel] = []

    def factory(i: int):
        if replay_only:  # no model is constructed; a miss raises ReplayMiss before anything is metered
            recorder = RecordingModel(None, recordings, name, i, replay_only=True)
            recorders.append(recorder)
            return recorder
        m = MeteredModel(inner, spend, name)
        if recordings:  # a turn served from the recordings is not a real call and is not metered
            m = RecordingModel(m, recordings, name, i, replay_only=False)
            recorders.append(m)
        return BudgetGuard(m, spend)

    def cost() -> dict[str, Any]:
        replayed = sum(r.hits for r in recorders) if recorders else None
        return spend.totals(replayed)

    try:
        report.behavior = run_compare(spec.metadata.name, target, {name: factory}, cases, repeats, on_progress,
                                      answers_dir=answers_dir, fatal=(ReplayMiss, BudgetExhausted))
    except (ReplayMiss, BudgetExhausted) as exc:
        report.behavior = exc.report
        report.behavior_model = name
        report.behavior_cost = cost()
        report.provenance["behaviour"] = "replay" if replay_only else "live"
        raise
    report.behavior_model = name
    report.behavior_cost = cost()
    report.provenance["behaviour"] = "replay" if replay_only else "live"
    return len(cases) * repeats


def profile_access(ref: str) -> str | None:
    """The access (api, subscription, local) of a model reference's profile, or None when it cannot be told."""
    try:
        from agent_providers import load_profiles

        profile = load_profiles().get(ref.split(":", 1)[0])
    except Exception:  # no providers package, or a broken config: treat the model as possibly paid
        return None
    return profile.access if profile else None
