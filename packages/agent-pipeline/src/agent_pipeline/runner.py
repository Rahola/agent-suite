"""The runner (ADR 0015): reads a pipeline, opens its run directory and ledger, and runs the stages in order.

It stops at the first stage that fails or waits for a person. A stage whose inputs are
unchanged since its last revision is not run again; changed inputs make it stale, and it
runs again as a new revision. Every ledger write goes through ``agent_spec.ledger`` and is
signed with the pipeline's key.

This version runs stage 4, ``static``, and stage 5, ``build``, on the path without a model,
and records the approvals that ``agent-pipeline approve`` signed (see ``approvals``).
``behaviour`` comes with #26.
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

import yaml

from agent_spec.ledger import (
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
from agent_spec.pipeline import Pipeline, PipelineError, check_pipeline, parse_pipeline

from . import approvals, build, static
from .approvals import ApprovalError
from .signing import LedgerSigner, SignatureError, check_key_location

EXIT_DONE, EXIT_FAILED, EXIT_USAGE, EXIT_WAITING, EXIT_BUDGET = 0, 1, 2, 3, 4

# Stages this version can run; the issue that adds each of the others.
IMPLEMENTED = {"static", "build"}
COMING = {"behaviour": "#26"}
EVIDENCE_DIR = "evidence"

ChecksFn = Callable[[Pipeline, Path, "Path | None"], list[Check]]


@dataclass
class Result:
    code: int
    lines: list[str] = field(default_factory=list)


class UsageError(Exception):
    """Wrong use or an input error: exit 2."""


def _profile_access(ref: str) -> str | None:
    from agent_testsuite.cli import profile_access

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

    code = EXIT_DONE
    for stage in pipeline.stage_names():
        latest = ledger.latest(stage)
        if latest is not None and latest.status == "running":
            finish_revision(ledger, stage, "failed", note="the run was interrupted before this revision finished")
            lines.append(f"{stage}: revision {latest.revision} was interrupted; it is recorded as failed and run again")
            latest = None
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
            break
        if stage not in IMPLEMENTED:
            lines.append(f"{stage}: this version of the runner cannot run it yet ({COMING.get(stage, 'a later issue')})")
            code = EXIT_USAGE
            break
        if stage == "build":
            # The format puts static before build, and the loop stops at static unless it is approved.
            assert build.precondition(ledger) is None, build.precondition(ledger)
            thresholds = build.thresholds(pipeline, base)
            missing = build.not_yet(pipeline, thresholds)
            if missing:
                lines.append(f"build: this version of the runner cannot run it yet: {missing}")
                code = EXIT_USAGE
                break
            status, stage_lines = _run_build(pipeline, base, pipeline_path.name, ledger, run_dir, signer,
                                             thresholds, build_fn or build.build_bundle)
        else:
            status, stage_lines = _run_static(pipeline, base, pipeline_path.name, ledger, run_dir, signer, checks_fn)
        lines.append(f"{stage}: revision {ledger.latest(stage).revision} {status}")
        lines += stage_lines
        if status == "passed":
            continue
        code = EXIT_WAITING if status == "waiting-approval" else EXIT_FAILED
        break

    # Stopped at a stage this version cannot run yet: the run is neither done nor waiting for anyone.
    ledger.status = {EXIT_DONE: "done", EXIT_WAITING: "waiting-approval", EXIT_FAILED: "failed", EXIT_USAGE: "running"}[code]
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
