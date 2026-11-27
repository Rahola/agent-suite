"""Stage 6, behaviour tests on a model (ADR 0015 decisions 6, 7 and 12).

When the pipeline has a ``behaviour`` stage, stages 5 and 6 are one factory call,
``build --model``. The runner records two ledger stages from it: ``build`` (the harness
domains and the bundle) and ``behaviour`` (the behaviour domains, the provenance, the cost
and the saved answers).

Before any model is used, the harness domains are checked without a model. An agent that
fails them never reaches a paid model.

Replay or live (decision 6). The recordings are enough when ``recordings/recordings.json``
holds the sha256 of the spec, the policy and the test cases and the model reference the
pipeline names. A replay calls no model. A replay miss is never a pass: the attempt ends,
nothing is recorded for it, and a live run is needed.

The budget (decision 7). A live run on an ``access: api`` profile needs a price for the
model in its profile, ``budget.limit_eur`` in the pipeline, and a signed budget
confirmation (``agent-pipeline confirm-budget``) newer than the last live run. When the
spend reaches the limit the run stops; the ledger records the spend (exit 4). Subscription
and local models record tokens only.
"""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from agent_factory.build import BudgetExhausted, FactoryError
from agent_spec.ledger import Cost, DomainResult, Ledger
from agent_spec.pipeline import Pipeline
from agent_testsuite.behavior import BEHAVIOR_DOMAINS
from agent_testsuite.core import DEFAULT_THRESHOLD
from agent_testsuite.gate import RECORDINGS_FILE, key_mismatches, load_replay_key, model_access, model_price, replay_key
from agent_testsuite.recording import ReplayMiss

from . import approvals, build

ANSWERS_DIR = "answers"
BUDGET_NOTE = "the budget ran out"  # how a behaviour revision stopped by the budget begins its note
# How a build revision begins its note when its harness domains passed but no bundle was written because
# behaviour stopped: the stage is "failed" (its output, the bundle, does not exist), and behaviour says why.
NO_BUNDLE_NOTE = "the harness domains passed; no bundle"


def no_bundle_because_of_behaviour(revision) -> bool:
    return revision is not None and revision.status == "failed" and (revision.note or "").startswith(NO_BUNDLE_NOTE)


def stopped_by_budget(revision) -> bool:
    return revision is not None and revision.status == "failed" and (revision.note or "").startswith(BUDGET_NOTE)


@dataclass
class Plan:
    mode: str  # "replay" or "live"
    why: str
    blocked: str | None = None  # why a live run cannot start; None when it can
    waiting: bool = False  # blocked only by a person's budget confirmation (exit 3), not by an input error (exit 2)
    budget_eur: float | None = None


@dataclass
class Unit:
    """What the combined call produced, for both ledger stages."""

    build: build.Outcome
    build_outputs: list[str] = field(default_factory=list)  # paths relative to the run directory
    status: str = "failed"  # of behaviour: waiting-approval or failed
    results: dict[str, DomainResult] = field(default_factory=dict)
    cost: Cost | None = None
    provenance: str | None = None
    evidence: list[str] = field(default_factory=list)
    note: str = ""
    budget_ran_out: bool = False
    replay_missed: str | None = None


def recordings_dir(pipeline: Pipeline, base: Path) -> Path | None:
    behaviour = pipeline.behaviour()
    return base / behaviour.recordings if behaviour and behaviour.recordings else None


def replay_check(pipeline: Pipeline, base: Path) -> tuple[bool, str]:
    """Whether the recordings are enough for this pipeline's inputs and model (decision 6), and why."""
    s, behaviour = pipeline.subject, pipeline.behaviour()
    folder = recordings_dir(pipeline, base)
    if folder is None:
        return False, "the pipeline names no recordings directory"
    recorded = load_replay_key(folder)
    if recorded is None:
        return False, f"no recordings yet ({behaviour.recordings} has no recordings.json)"
    current = replay_key(base / s.spec, base / s.policy, base / s.tasks if s.tasks else None, behaviour.model)
    mismatches = key_mismatches(recorded, current)
    if mismatches:
        return False, "the recordings do not match: " + "; ".join(mismatches)
    return True, "the recordings match the spec, the policy, the test cases and the model"


@dataclass
class Estimate:
    """What a live behaviour run can cost (#39). Nothing here changes the limit, which comes only from the pipeline."""

    runs: int  # agent runs: behaviour cases × repeats
    max_tokens: int  # the spec's budgets.max_tokens, per agent run
    price: tuple[float, float]  # EUR per million input and output tokens
    upper_eur: float
    estimate_eur: float | None = None
    basis: str | None = None

    def lines(self) -> list[str]:
        pin, pout = self.price
        out = [f"cost: at most about {self.upper_eur:.2f} EUR: {self.runs} agent runs × {self.max_tokens} tokens (the spec's "
               f"max_tokens) at {max(pin, pout)} EUR per million tokens, the higher of the input and output price; "
               "an agent run stops after the turn that passes max_tokens, so it can go over by one turn"]
        if self.estimate_eur is not None:
            out.append(f"cost: estimated {self.estimate_eur:.2f} EUR, from {self.basis}")
        return out


@dataclass
class NoEstimate:
    """Why there are no figures, when a price exists but the estimate cannot be made."""

    reason: str

    def lines(self) -> list[str]:
        return [f"cost: no estimate: {self.reason}"]


def _recorded_tokens(folder: Path) -> tuple[int, int, int] | None:
    """(turns, input tokens, output tokens) in a complete recording, or None."""
    if not (folder / RECORDINGS_FILE).is_file():
        return None
    turns = tin = tout = 0
    for path in folder.glob("*.json"):
        if path.name == RECORDINGS_FILE:
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            tin, tout, turns = tin + int(data.get("input_tokens") or 0), tout + int(data.get("output_tokens") or 0), turns + 1
        except (OSError, ValueError, TypeError):
            continue
    return (turns, tin, tout) if turns else None


def estimate(pipeline: Pipeline, base: Path, ledger: Ledger, providers: str | None = None) -> Estimate | NoEstimate | None:
    """An upper bound and, when there is history, an estimate of a live run's cost.

    None without a price (nothing is counted in EUR); ``NoEstimate`` with the reason when the
    figures cannot be made.

    The upper bound: behaviour cases × repeats × the spec's max_tokens, priced at the higher of the
    input and output price. The estimate: the tokens per agent run of this run's last live revision,
    else the tokens of an earlier complete recording (even a stale one), at today's price.
    """
    from agent_factory.build import FactoryError as _FactoryError, behaviour_case_count
    from agent_spec import load_spec

    behaviour = pipeline.behaviour()
    s = pipeline.subject
    try:
        price = model_price(behaviour.model, providers)
    except ValueError as exc:
        return NoEstimate(f"the model {behaviour.model!r} cannot be resolved: {exc}")
    if price is None:
        return None
    try:
        spec = load_spec(base / s.spec)
        cases = behaviour_case_count(base / s.spec, base / s.tasks if s.tasks else None, s.tools,
                                     base / s.mcp if s.mcp else None, spec=spec)
    except (ValueError, OSError, _FactoryError) as exc:
        return NoEstimate(f"the behaviour cases cannot be counted: {exc}")
    max_tokens = spec.budgets.max_tokens
    pin, pout = price
    runs = cases * behaviour.repeats
    est = Estimate(runs=runs, max_tokens=max_tokens, price=price, upper_eur=runs * max_tokens * max(pin, pout) / 1e6)

    paid = [r for r in ledger.stages.get("behaviour", []) if r.provenance == "live" and r.cost and r.repeats]
    if paid and cases:
        last = paid[-1]
        # The agent runs that revision itself scored, from its own results: the case count may have changed since.
        done = sum(r.runs for r in last.results.values()) or cases * last.repeats
        per_in, per_out = last.cost.input_tokens / done, last.cost.output_tokens / done
        est.estimate_eur = runs * (per_in * pin + per_out * pout) / 1e6
        est.basis = (f"behaviour revision {last.revision} of this run ({last.cost.input_tokens} input + "
                     f"{last.cost.output_tokens} output tokens over {done} agent runs), at today's price")
        return est
    folder = recordings_dir(pipeline, base)
    recorded = _recorded_tokens(folder) if folder else None
    if recorded:
        turns, tin, tout = recorded
        est.estimate_eur = (tin * pin + tout * pout) / 1e6
        est.basis = (f"an earlier complete recording in {behaviour.recordings} ({turns} turns, {tin} input + {tout} output "
                     "tokens), at today's price; it is on the high side, since turns that still match the recording are "
                     "replayed and cost nothing")
    return est


def live_plan(pipeline: Pipeline, ledger: Ledger, why: str, providers: str | None = None) -> Plan:
    """What a live run needs (decision 7), and whether it has it."""
    behaviour = pipeline.behaviour()
    model_name = behaviour.model.partition(":")[2]
    try:
        access, priced = model_access(behaviour.model, providers)
    except ValueError as exc:
        return Plan("live", why, blocked=f"the model {behaviour.model!r} cannot be resolved: {exc}")
    if access != "api":
        return Plan("live", why)  # subscription or local: tokens only, their own quota is the limit
    missing = []
    if not priced:
        missing.append(f"a price for {model_name!r} in the provider profile (prices.{model_name}: {{input, output}} in EUR per million tokens)")
    if behaviour.budget is None:
        missing.append("a budget in the pipeline (behaviour.budget.limit_eur)")
    if missing:
        return Plan("live", why, blocked="a live run on a paid model needs " + " and ".join(missing))
    limit = behaviour.budget.limit_eur
    if approvals.valid_confirmation(ledger, limit) is None:
        return Plan("live", why, waiting=True, budget_eur=limit,
                    blocked=f"a live run on a paid model needs a signed budget confirmation of {limit:.2f} EUR newer than the "
                            "last live run: agent-pipeline confirm-budget")
    return Plan("live", why, budget_eur=limit)


def _split(results: dict[str, DomainResult]) -> tuple[dict[str, DomainResult], dict[str, DomainResult]]:
    harness = {d: r for d, r in results.items() if d not in BEHAVIOR_DOMAINS}
    behaviour = {d: r for d, r in results.items() if d in BEHAVIOR_DOMAINS}
    return harness, behaviour


def _report_results(report: Any, thresholds: dict[str, float]) -> dict[str, DomainResult]:
    results = {}
    for domain in report.domains:
        passed, runs, _ = report.counts(domain)
        results[domain] = DomainResult(passed=passed, runs=runs, threshold=report.threshold(domain) if report.gated(domain) else None)
    for domain in report.domains_not_run:
        results[domain] = DomainResult(passed=0, runs=0, threshold=thresholds.get(domain, DEFAULT_THRESHOLD))
    return results


def _cost(data: dict | None) -> Cost | None:
    if not data:
        return None
    return Cost(input_tokens=data.get("input_tokens", 0), output_tokens=data.get("output_tokens", 0), eur=data.get("eur"),
                profile=data.get("profile"), access=data.get("access"), price=data.get("price"),
                providers_sha256=data.get("providers_sha256"))


def _budget_cost(exc: BudgetExhausted) -> Cost:
    """The spend of a run the budget stopped, with what it was counted with (#38).

    The factory always attaches the report with its cost; a missing one is a bug, and it fails
    loudly here rather than recording a cost without its profile and price.
    """
    cost = _cost(exc.report.behavior_cost if exc.report is not None else None)
    if cost is None:
        raise RuntimeError("the budget stopped the run, but the factory reported no cost; the spend cannot be recorded")
    return cost


def _below(results: dict[str, DomainResult]) -> list[str]:
    out = []
    for domain, r in results.items():
        if r.threshold is None:
            continue
        if r.runs == 0:
            out.append(f"{domain}: not run, and the policy requires it (threshold {r.threshold})")
        elif r.passed / r.runs < r.threshold:
            out.append(f"{domain}: {r.passed}/{r.runs} passed, below the threshold {r.threshold}")
    return out


def harness_check(pipeline: Pipeline, base: Path, run_dir: Path, revision: int, thresholds: dict[str, float],
                  build_fn: build.BuildFn) -> build.Outcome:
    """The build and its harness domains without a model, into a scratch directory that is removed.

    An agent that fails here never reaches a model. Behaviour domains the policy requires show as
    not run; that alone does not fail the check (``harness_ok``).
    """
    scratch = run_dir / build.BUNDLE_DIR / f".harness-r{revision}"
    try:
        outcome = build.run_build(pipeline, base, run_dir, scratch, thresholds, build_fn)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    outcome.results = _split(outcome.results)[0]
    return outcome


def combined(pipeline: Pipeline, base: Path, run_dir: Path, revision: int, thresholds: dict[str, float],
             plan: Plan, build_fn: build.BuildFn, harness: build.Outcome, providers: str | None = None) -> Unit:
    """One ``build --model`` call, replayed or live. Says what to record in both stages."""
    s, behaviour = pipeline.subject, pipeline.behaviour()
    out = run_dir / build.BUNDLE_DIR / f"r{revision}"
    answers = Path(ANSWERS_DIR) / f"r{revision}"
    kwargs: dict[str, Any] = {
        "spec_path": base / s.spec, "out": out, "policy_path": base / s.policy,
        "catalog_path": base / s.catalog if s.catalog else None, "tasks_path": base / s.tasks if s.tasks else None,
        "tools_ref": s.tools, "mcp_config": base / s.mcp if s.mcp else None, "force": True,
        "model": behaviour.model, "repeats": behaviour.repeats, "providers": providers,
        "answers_dir": str(run_dir / answers),
        "recordings": recordings_dir(pipeline, base), "replay_only": plan.mode == "replay",
        "budget_eur": plan.budget_eur if plan.mode == "live" else None,
    }
    command = build.command(pipeline, out.relative_to(run_dir).as_posix()) + f" --model {behaviour.model} --repeats {behaviour.repeats}" \
        + (f" --recordings {behaviour.recordings}" if behaviour.recordings else "") + (" --replay-only" if plan.mode == "replay" else "") \
        + (f" --budget-eur {plan.budget_eur}" if kwargs["budget_eur"] is not None else "")
    try:
        manifest = build_fn(**kwargs)
    except BudgetExhausted as exc:
        results = _report_results(exc.report, thresholds) if exc.report else {}
        harness_results, behaviour_results = _split(results)
        spent = f"{exc.eur:.4f} EUR" if exc.eur is not None else "an uncounted amount"
        note = f"{BUDGET_NOTE} in case {exc.case_id or '?'}: {spent} of the {plan.budget_eur:.2f} EUR limit spent; no bundle was written"
        b = build.Outcome(False, [build.Check(command=command, exit=1, findings=[str(exc)])], harness_results or harness.results,
                          note=f"{NO_BUNDLE_NOTE}, because the behaviour run stopped: " + note, harness_ok=True)
        return Unit(build=b, results=behaviour_results, provenance="live", note=note, budget_ran_out=True,
                    cost=_budget_cost(exc),
                    evidence=[answers.as_posix()] if (run_dir / answers).is_dir() else [])
    except FactoryError as exc:
        if isinstance(exc.__cause__, ReplayMiss):
            return Unit(build=harness, replay_missed=str(exc))
        if exc.report is None or exc.report.behavior is None:
            failed = build.Outcome(False, [build.Check(command=command, exit=1, findings=[str(exc), *exc.details])],
                                   harness.results, note=f"the build with the model was refused: {exc}")
            return Unit(build=failed, note=f"not run: {exc}")
        results = _report_results(exc.report, thresholds)
        harness_results, behaviour_results = _split(results)
        below = _below(behaviour_results)
        b = build.Outcome(False, [build.Check(command=command, exit=1, findings=[str(exc), *exc.details])], harness_results,
                          note=f"{NO_BUNDLE_NOTE}, because the behaviour domains failed", harness_ok=True)
        return Unit(build=b, results=behaviour_results, cost=_cost(exc.report.behavior_cost),
                    provenance=exc.report.provenance.get("behaviour"),
                    evidence=[answers.as_posix()] if (run_dir / answers).is_dir() else [],
                    note="the behaviour domains failed: " + "; ".join(below or [str(exc)]) + "; revise the spec")
    except Exception as exc:  # an unexpected error is a failed stage on the record, not a lost one
        error = f"{type(exc).__name__}: {exc}"
        failed = build.Outcome(False, [build.Check(command=command, exit=1, findings=[f"unexpected error: {error}"])],
                               harness.results, note=f"the build with the model stopped with an unexpected error: {error}")
        return Unit(build=failed, note=f"not run: {error}")

    gate = manifest["gate"]
    results = {d: DomainResult(passed=v["passed"], runs=v["runs"],
                               threshold=thresholds.get(d, DEFAULT_THRESHOLD) if (d not in BEHAVIOR_DOMAINS or d in thresholds) else None)
               for d, v in gate["domains"].items()}
    harness_results, behaviour_results = _split(results)
    manual = gate.get("manual_controls") or []
    b = build.Outcome(True, [build.Check(command=command, exit=0, findings=[f"bundle digest {manifest['digest']}",
                                                                              *(f"manual control still open: {m}" for m in manual)])],
                      harness_results, note=f"bundle {manifest['digest']}" + (f"; open manual controls: {', '.join(manual)}" if manual else ""),
                      harness_ok=True)
    evidence = [answers.as_posix()] if (run_dir / answers).is_dir() else []
    ungated = [d for d, r in behaviour_results.items() if r.threshold is None]
    note = f"{gate.get('provenance')} on {behaviour.model}; the behaviour domains passed their thresholds" \
        + (f"; {', '.join(ungated)} have no threshold in the policy and are reported only" if ungated else "")
    return Unit(build=b, build_outputs=[out.relative_to(run_dir).as_posix()], status="waiting-approval",
                results=behaviour_results, cost=_cost(gate.get("cost")), provenance=gate.get("provenance"),
                evidence=evidence, note=note)
