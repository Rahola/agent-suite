"""The runner (ADR 0015): reads a pipeline, opens its run directory and ledger, and runs the stages in order.

It stops at the first stage that fails or waits for a person. A stage whose inputs are
unchanged since its last revision is not run again; changed inputs make it stale, and it
runs again as a new revision. Every ledger write goes through ``agent_spec.ledger`` and is
signed with the pipeline's key.

It runs stage 4, ``static``; stage 5, ``build``; and stage 6, ``behaviour``, which with
``build`` is one ``build --model`` call recorded as two stages (see ``behaviour``). It
records the approvals and budget confirmations that people signed (see ``approvals``).
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

import yaml

from agent_factory import LedgerSignatureError as SignatureError
from agent_spec import (
    LEDGER_FILE,
    Check,
    FileDigest,
    Ledger,
    LedgerError,
    digest,
    finish_revision,
    is_current,
    new_ledger,
    refresh_staleness,
    start_revision,
)
from agent_spec import Pipeline, PipelineError, check_pipeline, parse_pipeline

from . import approvals, behaviour, build, static
from .approvals import ApprovalError
from .signing import LedgerSigner, check_key_location

EXIT_DONE, EXIT_FAILED, EXIT_USAGE, EXIT_WAITING, EXIT_BUDGET = 0, 1, 2, 3, 4

# Stages this version can run; the issue that adds each of the others.
IMPLEMENTED = {"static", "build", "behaviour"}
COMING: dict[str, str] = {}
EVIDENCE_DIR = "evidence"

ChecksFn = Callable[[Pipeline, Path, "Path | None"], list[Check]]


@dataclass
class Result:
    code: int
    lines: list[str] = field(default_factory=list)


class UsageError(Exception):
    """Wrong use or an input error: exit 2."""


def _profile_access(ref: str) -> str | None:
    from agent_testsuite import profile_access

    return profile_access(ref)


def load(pipeline_path: Path) -> Pipeline:
    try:
        raw = yaml.safe_load(pipeline_path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise UsageError(f"{pipeline_path}: {exc}") from exc
    try:
        pipeline = parse_pipeline(raw)
    except PipelineError as exc:
        raise UsageError(f"{pipeline_path}: {exc}") from exc
    problems = check_pipeline(pipeline, pipeline_path.parent, raw=raw, access_of=_profile_access)
    if problems:
        raise UsageError(f"{pipeline_path}: the pipeline cannot be run:\n  " + "\n  ".join(problems))
    return pipeline


def check_name(check: Check) -> str:
    """'lint', 'spec diff', 'policy sources' … from the check's command."""
    words = check.command.removeprefix("agent-suite ").split()
    return " ".join(words[:2]) if words and words[0] in ("spec", "policy") else (words[0] if words else check.command)


def _approved_spec_copy(ledger: Ledger, run_dir: Path) -> tuple[Path | None, str | None]:
    """The spec as it was last approved: the evidence copy of the latest static revision that carries an approval."""
    for revision in reversed(ledger.stages.get("static", [])):
        if revision.approval is None:
            continue
        for entry in revision.evidence:
            if entry.base == "run":
                if not is_current(entry, {"run": run_dir, "pipeline": run_dir}):
                    return None, f"the copy of the spec approved in revision {revision.revision} ({entry.path}) was changed or removed"
                return run_dir / entry.path, None
        return None, f"revision {revision.revision} was approved but kept no copy of the spec"
    return None, None


def _run_static(pipeline: Pipeline, base: Path, pipeline_file: str, ledger: Ledger, run_dir: Path,
                signer: LedgerSigner, checks_fn: ChecksFn) -> tuple[str, list[str]]:
    keys = [a.public_key for a in pipeline.approvers]  # a replaced approver key lapses the approvals too
    inputs = [digest(rel, base) for rel in dict.fromkeys((pipeline_file, *static.inputs(pipeline), *keys))]
    revision = start_revision(ledger, "static", inputs)
    signer.save(ledger, run_dir)  # the running revision is recorded before the checks run

    approved, problem = _approved_spec_copy(ledger, run_dir)
    checks = checks_fn(pipeline, base, approved)
    if problem:
        checks.append(Check(command="agent-suite spec diff", exit=1, findings=[problem]))

    copy = Path(EVIDENCE_DIR) / "static" / f"r{revision.revision}" / Path(pipeline.subject.spec).name
    evidence = []
    try:
        (run_dir / copy).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(base / pipeline.subject.spec, run_dir / copy)
        evidence = [digest(copy.as_posix(), run_dir, base="run")]
    except (OSError, LedgerError) as exc:
        checks.append(Check(command="keep a copy of the spec as evidence", exit=1, findings=[f"{pipeline.subject.spec}: {exc}"]))

    failed = [c for c in checks if c.exit != 0]
    status = "failed" if failed else "waiting-approval"
    note = (f"failed: {', '.join(check_name(c) for c in failed)}" if failed
            else "the static checks passed; a person approves the spec next")
    finish_revision(ledger, "static", status, checks=checks, evidence=evidence, note=note)
    lines = [f"  {'ok  ' if c.exit == 0 else 'FAIL'} {c.command}" + "".join(f"\n         {f}" for f in c.findings) for c in checks]
    return status, lines


def _run_build(pipeline: Pipeline, base: Path, pipeline_file: str, ledger: Ledger, run_dir: Path,
               signer: LedgerSigner, thresholds: dict[str, float], build_fn: build.BuildFn) -> tuple[str, list[str]]:
    inputs = [digest(rel, base) for rel in (pipeline_file, *build.inputs(pipeline))]
    revision = start_revision(ledger, "build", inputs)
    signer.save(ledger, run_dir)  # the running revision is recorded before the build runs

    out = run_dir / build.BUNDLE_DIR / f"r{revision.revision}"
    outcome = build.run_build(pipeline, base, run_dir, out, thresholds, build_fn)
    outputs = [digest(out.relative_to(run_dir).as_posix(), run_dir, base="run")] if outcome.passed else []
    status = "passed" if outcome.passed else "failed"
    finish_revision(ledger, "build", status, checks=outcome.checks, results=outcome.results, outputs=outputs, note=outcome.note)
    lines = [f"  {name} {r.passed}/{r.runs}" + (f" (threshold {r.threshold})" if r.threshold is not None else "")
             for name, r in outcome.results.items()]
    lines += [f"  {'ok  ' if c.exit == 0 else 'FAIL'} {c.command}" + "".join(f"\n         {f}" for f in c.findings)
              for c in outcome.checks]
    if outcome.passed:
        lines.append(f"  bundle: {out}")
    return status, lines


def _domain_lines(results) -> list[str]:
    return [f"  {name} {r.passed}/{r.runs}" + (f" (threshold {r.threshold})" if r.threshold is not None else " (no threshold)")
            for name, r in results.items()]


def _check_lines(checks) -> list[str]:
    return [f"  {'ok  ' if c.exit == 0 else 'FAIL'} {c.command}" + "".join(f"\n         {f}" for f in c.findings) for c in checks]


def _run_unit(pipeline: Pipeline, base: Path, pipeline_file: str, ledger: Ledger, run_dir: Path, signer: LedgerSigner,
              build_fn: build.BuildFn) -> tuple[int, str | None, list[str]]:
    """Stages 5 and 6 as one ``build --model`` call (ADR 0015 decision 12). Returns (exit code, run status, lines)."""
    thresholds = build.thresholds(pipeline, base)
    inputs = [digest(rel, base) for rel in (pipeline_file, *build.inputs(pipeline))]
    number = (ledger.latest("build").revision + 1) if ledger.latest("build") else 1
    lines: list[str] = []

    harness = behaviour.harness_check(pipeline, base, run_dir, number, thresholds, build_fn)
    if not harness.harness_ok:
        start_revision(ledger, "build", inputs)
        finish_revision(ledger, "build", "failed", checks=harness.checks, results=harness.results, note=harness.note)
        lines += [f"build: revision {number} failed (checked without a model; no model was used)",
                  *_domain_lines(harness.results), *_check_lines(harness.checks)]
        return EXIT_FAILED, "failed", lines

    ok, why = behaviour.replay_check(pipeline, base)
    plan = behaviour.Plan("replay", why) if ok else behaviour.live_plan(pipeline, ledger, f"live: {why}")
    for attempt in range(2):
        if plan.blocked:
            lines.append(f"behaviour: not started ({plan.why}): {plan.blocked}")
            if plan.waiting:
                est = behaviour.estimate(pipeline, base, ledger)
                lines += [f"  {line}" for line in (est.lines() if est else [])]
                lines.append(f"next: a listed approver confirms the budget: agent-pipeline confirm-budget {run_dir} --by NAME "
                             f"--key KEY --limit-eur {plan.budget_eur} --provider-cap-eur CAP")
                return EXIT_WAITING, "waiting-approval", lines
            return EXIT_USAGE, None, lines
        lines.append(f"behaviour: {plan.mode} ({plan.why})")
        started = datetime.now(timezone.utc)
        if plan.mode == "live":  # costs money: the running revisions are on record before the first model call
            start_revision(ledger, "build", inputs, now=started)
            start_revision(ledger, "behaviour", inputs, now=started)
            signer.save(ledger, run_dir)
        unit = behaviour.combined(pipeline, base, run_dir, number, thresholds, plan, build_fn, harness)
        if unit.replay_missed:  # never a pass, and nothing is recorded for it: a live run is needed
            lines.append(f"behaviour: replay missed ({unit.replay_missed}); a live run is needed")
            plan = behaviour.live_plan(pipeline, ledger, "live: the replay missed a turn")
            continue
        break
    if plan.mode == "replay":
        start_revision(ledger, "build", inputs, now=started)
        start_revision(ledger, "behaviour", inputs, now=started)

    b = unit.build
    outputs = [digest(o, run_dir, base="run") for o in unit.build_outputs]
    finish_revision(ledger, "build", "passed" if b.passed else "failed", checks=b.checks, results=b.results,
                    outputs=outputs, note=b.note)
    spec_behaviour = pipeline.behaviour()
    evidence = [digest(e, run_dir, base="run") for e in unit.evidence]
    if spec_behaviour.recordings and (base / spec_behaviour.recordings).is_dir() and unit.provenance:
        # Which recordings were replayed, or what the live run recorded: a later change to them makes the stage stale.
        evidence.append(digest(spec_behaviour.recordings, base))
    finish_revision(ledger, "behaviour", unit.status, model=spec_behaviour.model, provenance=unit.provenance,
                    repeats=spec_behaviour.repeats, results=unit.results, cost=unit.cost, evidence=evidence, note=unit.note)
    lines += [f"build: revision {number} {'passed' if b.passed else 'failed'}", *_domain_lines(b.results), *_check_lines(b.checks)]
    lines += [f"behaviour: revision {ledger.latest('behaviour').revision} {unit.status}", *_domain_lines(unit.results)]
    if unit.cost:
        eur = f", {unit.cost.eur:.4f} EUR" if unit.cost.eur is not None else " (not counted in EUR)"
        lines.append(f"  cost: {unit.cost.input_tokens} input + {unit.cost.output_tokens} output tokens{eur}")
    lines.append(f"  {unit.note}")
    if unit.evidence:
        lines.append(f"  saved answers: {run_dir / unit.evidence[0]}")
    if unit.budget_ran_out:
        return EXIT_BUDGET, "budget-exhausted", lines
    if unit.status == "waiting-approval":
        lines.append(f"next: a listed approver approves the agent: agent-pipeline approve {run_dir} --stage agent --by NAME --key KEY")
        return EXIT_WAITING, "waiting-approval", lines
    if not b.harness_ok:
        return EXIT_FAILED, "failed", lines
    return EXIT_FAILED, "needs-revision", lines  # ADR 0015 decision 5: the spec is revised and approved again


def run(pipeline_path: str | Path, run_dir: str | Path, signing_key: str | Path,
        checks_fn: ChecksFn = static.run_checks, build_fn: build.BuildFn | None = None) -> Result:
    pipeline_path, run_dir, key = Path(pipeline_path), Path(run_dir), Path(signing_key)
    try:
        pipeline = load(pipeline_path)
        if not key.is_file():
            raise UsageError(f"the signing key {key} does not exist")
        check_key_location(key, pipeline_path.parent, Path.cwd())
        signer = LedgerSigner(key)
        if (run_dir / LEDGER_FILE).exists():
            ledger = signer.open(run_dir)
            if ledger.subject != pipeline.metadata.name:
                raise UsageError(f"{run_dir} is the run of {ledger.subject!r}, not of {pipeline.metadata.name!r}; use another --run-dir")
        else:
            ledger = None
    except (UsageError, SignatureError, LedgerError) as exc:
        return Result(EXIT_USAGE, [f"error: {exc}"])

    base = pipeline_path.parent.resolve()
    run_dir = run_dir.resolve()
    pipeline_digest = digest(pipeline_path.name, base)
    if ledger is None:
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        ledger = new_ledger(f"{today}-{pipeline.metadata.name}", pipeline_digest, pipeline.metadata.name)
    ledger.pipeline = pipeline_digest

    lines = [f"run {ledger.run}: {pipeline.metadata.name}, stages {' → '.join(pipeline.stage_names())}"]
    for stage in refresh_staleness(ledger, {"pipeline": base, "run": run_dir}, order=pipeline.stage_names()):
        lines.append(f"{stage}: stale (an input changed since its last revision)")
    try:
        lines += approvals.apply_pending(ledger, pipeline, base, run_dir)
        approvals.write_pointer(run_dir, pipeline_path)
    except (ApprovalError, OSError) as exc:
        return Result(EXIT_USAGE, lines + [f"error: {exc}",
                                           f"the ledger is unchanged; remove or replace the file under {run_dir / approvals.APPROVALS_DIR} to go on"])

    # Revisions an earlier run left running (it was interrupted) are recorded as failed, all stages at once:
    # build and behaviour are started together by one call.
    interrupted = set()
    for stage in pipeline.stage_names():
        latest = ledger.latest(stage)
        if latest is not None and latest.status == "running":
            finish_revision(ledger, stage, "failed", note="the run was interrupted before this revision finished")
            lines.append(f"{stage}: revision {latest.revision} was interrupted; it is recorded as failed and run again")
            interrupted.add(stage)

    code, run_status = EXIT_DONE, None
    for stage in pipeline.stage_names():
        latest = None if stage in interrupted else ledger.latest(stage)
        if stage == "build" and behaviour.no_bundle_because_of_behaviour(latest) and ledger.latest("behaviour") \
                and ledger.latest("behaviour").status != "stale" and "behaviour" not in interrupted:
            # Failed only because behaviour stopped: the behaviour revision decides what happens next.
            lines.append(f"build: revision {latest.revision} wrote no bundle because behaviour stopped (see behaviour)")
            continue
        if stage == "behaviour" and behaviour.stopped_by_budget(latest):
            limit = pipeline.behaviour().budget.limit_eur if pipeline.behaviour().budget else None
            if limit is not None and approvals.valid_confirmation(ledger, limit) is not None:
                # A newer confirmation is a person's consent to spend up to the same limit once more; the limit itself
                # changes only with the pipeline file. Turns already recorded are replayed, not paid for again.
                lines.append(f"behaviour: revision {latest.revision} ran out of budget; a newer budget confirmation allows another live run")
                latest = None
            else:
                lines.append(f"behaviour: revision {latest.revision} ran out of budget ({latest.note}); "
                             "a new budget confirmation allows another live run at the same limit")
                code, run_status = EXIT_BUDGET, "budget-exhausted"
                break
        if latest is not None and latest.status != "stale":
            if latest.status == "approved":
                lines.append(f"{stage}: revision {latest.revision} approved by {latest.approval.by}")
                continue
            if latest.status == "passed":
                lines.append(f"{stage}: revision {latest.revision} already passed with these inputs; not run again")
                continue
            if latest.status == "waiting-approval":
                lines.append(f"{stage}: revision {latest.revision} already passed with these inputs and waits for approval; not run again")
                code = EXIT_WAITING
            else:
                lines.append(f"{stage}: revision {latest.revision} failed with these inputs; not run again until an input changes")
                code = EXIT_FAILED
                if stage == "behaviour":
                    run_status = "needs-revision"  # ADR 0015 decision 5: the spec is revised and approved again
            break
        if stage not in IMPLEMENTED:
            lines.append(f"{stage}: this version of the runner cannot run it yet ({COMING.get(stage, 'a later issue')})")
            code = EXIT_USAGE
            break
        if stage in ("build", "behaviour") and pipeline.behaviour() is not None:
            # The format puts static before build, and the loop stops at static unless it is approved.
            assert build.precondition(ledger) is None, build.precondition(ledger)
            code, run_status, unit_lines = _run_unit(pipeline, base, pipeline_path.name, ledger, run_dir, signer,
                                                     build_fn or build.build_bundle)
            lines += unit_lines
            break
        if stage == "build":
            assert build.precondition(ledger) is None, build.precondition(ledger)
            status, stage_lines = _run_build(pipeline, base, pipeline_path.name, ledger, run_dir, signer,
                                             build.thresholds(pipeline, base), build_fn or build.build_bundle)
        else:
            status, stage_lines = _run_static(pipeline, base, pipeline_path.name, ledger, run_dir, signer, checks_fn)
        lines.append(f"{stage}: revision {ledger.latest(stage).revision} {status}")
        lines += stage_lines
        if status == "passed":
            continue
        code = EXIT_WAITING if status == "waiting-approval" else EXIT_FAILED
        break

    statuses = {EXIT_DONE: "done", EXIT_WAITING: "waiting-approval", EXIT_FAILED: "failed", EXIT_BUDGET: "budget-exhausted"}
    # A run stopped by an input error is neither done nor waiting for anyone: it stays "running".
    ledger.status = run_status or statuses.get(code, "running")
    if code == EXIT_WAITING and ledger.latest("static") and ledger.latest("static").status == "waiting-approval":
        if "build" in pipeline.stage_names():
            lines.append(f"build: not started: {build.precondition(ledger)}")
        lines.append(f"next: a listed approver approves the spec: agent-pipeline approve {run_dir} --stage spec --by NAME --key KEY")
    try:
        signer.save(ledger, run_dir)
    except LedgerError as exc:
        return Result(EXIT_USAGE, lines + [f"error: {exc}"])
    lines.append(f"ledger: {run_dir / LEDGER_FILE} (signed, key {signer.keyid})")
    return Result(code, lines)
