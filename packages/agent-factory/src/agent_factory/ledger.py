"""The run ledger, read by the factory: its signature and the release check (ADR 0016).

The pipeline (``agent-pipeline``) writes and signs the ledger; the factory only reads it. The
signature check lives here so that both can use it without the factory importing the pipeline.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from agent_spec import load_manifest
from agent_spec.ledger import LEDGER_FILE, Ledger, LedgerError, changed_inputs, digest, ledger_text, load_ledger

from .attest import keyid, load_public_key, verify_envelope
from .build import FactoryError

PAYLOAD_TYPE = "application/vnd.agent-suite.run-ledger+json"
SIGNATURE_FILE = LEDGER_FILE + ".sig"
PUBLIC_KEY_FILE = "ledger.pub"
POINTER_FILE = "pipeline.path"  # where the run's pipeline file is; trusted only if its digest matches the ledger


class LedgerSignatureError(ValueError):
    """The ledger's signature is missing, does not verify, or was made with another key."""


def verified_ledger(run_dir: str | Path, public_key=None, public_key_path: str | Path | None = None) -> Ledger:
    """The ledger in ``run_dir``, if ``ledger.json.sig`` verifies over its exact bytes. Raises LedgerSignatureError otherwise.

    The key is ``public_key``, else ``public_key_path``, else the ``ledger.pub`` stored in the run directory.
    """
    run_dir = Path(run_dir)
    ledger_file, sig_file = run_dir / LEDGER_FILE, run_dir / SIGNATURE_FILE
    if not ledger_file.is_file():
        raise LedgerSignatureError(f"no ledger at {ledger_file}")
    if not sig_file.is_file():
        raise LedgerSignatureError(f"{ledger_file} has no signature ({SIGNATURE_FILE} is missing); the ledger cannot be trusted")
    try:
        if public_key is None:
            public_key = load_public_key(public_key_path or run_dir / PUBLIC_KEY_FILE)
        envelope = json.loads(sig_file.read_text(encoding="utf-8"))
        payload = verify_envelope(envelope, PAYLOAD_TYPE, public_key)
    except (FactoryError, json.JSONDecodeError, OSError) as exc:
        raise LedgerSignatureError(f"the signature of {ledger_file} does not verify: {exc}") from exc
    if payload != ledger_file.read_bytes():
        raise LedgerSignatureError(f"the signature of {ledger_file} does not match its contents: the ledger was changed after it was signed")
    try:
        ledger = load_ledger(ledger_file)
    except LedgerError as exc:
        raise LedgerSignatureError(str(exc)) from exc
    if ledger_text(ledger).encode("utf-8") != payload:
        raise LedgerSignatureError(f"{ledger_file} is not in the form the runner writes")
    return ledger


def _pipeline_base(run_dir: Path, ledger: Ledger) -> tuple[Path | None, str | None]:
    pointer = run_dir / POINTER_FILE
    if not pointer.is_file():
        return None, f"{POINTER_FILE} is missing, so the files recorded beside the pipeline file cannot be checked"
    pipeline = Path(pointer.read_text(encoding="utf-8").strip())
    if pipeline.name != Path(ledger.pipeline.path).name:
        return None, f"{POINTER_FILE} names {pipeline.name}, but the run used {ledger.pipeline.path}"
    try:
        current = digest(pipeline.name, pipeline.parent).sha256
    except LedgerError:
        return None, f"the pipeline file {pipeline} named in {POINTER_FILE} is missing"
    if current != ledger.pipeline.sha256:
        return None, f"the pipeline file {pipeline} has changed since the run; run the pipeline again"
    return pipeline.parent, None


def release_check(run_dir: str | Path, pipeline_public_key: str | Path, bundle: str | Path) -> dict[str, Any]:
    """The ``ledger`` block of a release statement, if the run allows releasing ``bundle`` (ADR 0016).

    Raises FactoryError with every problem found. Nothing here trusts ``ledger.pub`` from the run
    directory: the pipeline's public key is given by the person releasing.
    """
    run_dir = Path(run_dir)
    if Path(pipeline_public_key).resolve().is_relative_to(run_dir.resolve()):
        raise FactoryError("the run ledger cannot be trusted", [
            f"the pipeline key {pipeline_public_key} is inside the run directory; give the pipeline's public key from where "
            "you keep it, since anyone who can write to the run directory can replace a key there"])
    try:
        ledger = verified_ledger(run_dir, public_key_path=pipeline_public_key)
    except LedgerSignatureError as exc:
        raise FactoryError("the run ledger cannot be trusted", [str(exc)]) from exc
    problems: list[str] = []
    if ledger.status != "done":
        problems.append(f"the run is {ledger.status}, not done: every stage must be passed or approved")
    latest_of = {stage: ledger.latest(stage) for stage in ledger.stages}
    for stage, latest in latest_of.items():
        if latest is None:
            problems.append(f"{stage} has no revision")
        elif latest.status not in ("passed", "approved"):
            problems.append(f"{stage} revision {latest.revision} is {latest.status}")

    base, problem = _pipeline_base(run_dir, ledger)
    if problem:
        problems.append(problem)
    else:
        for stage, latest in latest_of.items():
            changed = changed_inputs(latest, {"pipeline": base, "run": run_dir}) if latest else []
            if changed:
                problems.append(f"{stage} revision {latest.revision}: changed since the run: {', '.join(changed)}")

    build = ledger.latest("build")
    if build is None or not build.outputs:
        problems.append("the run built no bundle")
    else:
        built = run_dir / build.outputs[0].path
        try:
            built_digest = load_manifest(built)["digest"]
            given_digest = load_manifest(bundle)["digest"]
        except (OSError, ValueError, KeyError) as exc:
            problems.append(f"the bundle manifest cannot be read: {exc}")
        else:
            if built_digest != given_digest:
                problems.append(f"the bundle is {given_digest}, but the run built and approved {built_digest}")
        behaviour = ledger.latest("behaviour")
        if behaviour is not None:
            covered = behaviour.approval is not None and any(
                e.base == "run" and e.path == build.outputs[0].path for e in behaviour.approval.approved)
            if not covered:
                problems.append("the agent approval does not cover the run's bundle")
    if problems:
        raise FactoryError("the run does not allow this release", problems)

    approvals = []
    for stage, latest in latest_of.items():
        if latest is not None and latest.approval is not None:
            a = latest.approval
            approvals.append({"stage": stage, "revision": latest.revision, "by": a.by, "at": a.at.isoformat(), "keyid": a.keyid})
    return {
        "run": ledger.run,
        "subject": ledger.subject,
        "ledger_sha256": hashlib.sha256((run_dir / LEDGER_FILE).read_bytes()).hexdigest(),
        "pipeline_keyid": keyid(load_public_key(pipeline_public_key)),
        "approvals": approvals,
    }
