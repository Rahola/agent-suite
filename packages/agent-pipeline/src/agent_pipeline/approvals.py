"""Approvals (ADR 0015 decision 10): signed by a listed approver, recorded by the next run.

``agent-pipeline approve`` holds only the approver's key, not the pipeline's. So it does not
write ``ledger.json`` (which only the pipeline key signs). It writes a signed approval record,
``approvals/<stage>-r<revision>.json``, a DSSE envelope made with the approver's Ed25519 key.
The next ``agent-pipeline run`` verifies the record against the ``approvers`` listed in the
pipeline file and, if it holds, records it in the ledger and signs the ledger with the
pipeline key. The two keys never need to be in the same hands.

An approval counts only if:

- its signature verifies with the public key of the listed approver named in ``by``;
- it names the latest revision of the stage, and that revision is ``waiting-approval``;
- every file it approved still has the digest it approved.

What this proves and what it does not: that the record was signed with a listed approver's
key and that what it approved has not changed since. It does not prove who held the key;
v0.1 identity is a name and a key file, not proof of a person.
"""

from __future__ import annotations

import base64
import getpass
import json
import os
import socket
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from agent_factory.attest import keyid, load_private_key, load_public_key, sign_envelope, verify_envelope
from agent_factory.build import FactoryError
from agent_spec.ledger import Approval, Event, FileDigest, Ledger, Revision, changed_inputs, digest
from agent_spec.pipeline import Pipeline

PAYLOAD_TYPE = "application/vnd.agent-suite.approval+json"
APPROVAL_FORMAT = "agent-suite/approval-v0.1"
BUDGET_FORMAT = "agent-suite/budget-confirmation-v0.1"
BUDGET_PREFIX = "budget-"
APPROVALS_DIR = "approvals"
POINTER_FILE = "pipeline.path"  # where the run's pipeline file is; trusted only if its digest matches the ledger

# The two approval points are fixed by the format (ADR 0015 decision 2).
APPROVAL_STAGES = {"spec": "static", "agent": "behaviour"}


class ApprovalError(ValueError):
    """The approval was refused; the message says why."""


@dataclass
class Approver:
    name: str
    public_key: object
    keyid: str


def approvers(pipeline: Pipeline, base: Path) -> dict[str, Approver]:
    out = {}
    for entry in pipeline.approvers:
        try:
            key = load_public_key(base / entry.public_key)
        except (FactoryError, OSError) as exc:
            raise ApprovalError(f"the public key of approver {entry.name!r} ({entry.public_key}) cannot be read: {exc}") from exc
        out[entry.name] = Approver(entry.name, key, keyid(key))
    return out


def payload(run: str, stage: str, revision: int, approval: Approval) -> bytes:
    """The exact bytes an approver signs: the run, the stage, the revision and the approval without its signature."""
    data = approval.model_dump(mode="json", exclude={"signature", "keyid"}, exclude_none=True)
    record = {"format": APPROVAL_FORMAT, "run": run, "stage": stage, "revision": revision, **data}
    return json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def approval_file(run_dir: Path, stage: str, revision: int) -> Path:
    return run_dir / APPROVALS_DIR / f"{stage}-r{revision}.json"


def approved_files(ledger: Ledger, stage: str, revision: Revision, spec_path: str) -> list[FileDigest]:
    """Exactly what an approval of this revision approves (issue #27):
    the spec for the spec approval; the bundle and the behaviour evidence for the agent approval."""
    if stage == "static":
        entries = [e for e in revision.inputs if e.base == "pipeline" and e.path == spec_path]
    else:
        build = ledger.latest("build")
        entries = [*(build.outputs if build else []), *revision.outputs, *revision.evidence]
    if not entries:
        raise ApprovalError(f"{stage} revision {revision.revision} records nothing that could be approved")
    return entries


def _write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _listed_key(pipeline: Pipeline, base: Path, by: str, key_path: Path):
    """The listed approvers and ``by``'s private key, if ``by`` is listed and the key is the one listed for them."""
    listed = approvers(pipeline, base)
    if by not in listed:
        names = ", ".join(repr(n) for n in listed) or "none"
        raise ApprovalError(f"{by!r} is not a listed approver of this pipeline (listed: {names})")
    try:
        private = load_private_key(key_path)
    except FactoryError as exc:
        raise ApprovalError(str(exc)) from exc
    if keyid(private.public_key()) != listed[by].keyid:
        raise ApprovalError(f"the key {key_path} is not the key listed for {by!r} ({listed[by].keyid}); "
                            "a record counts only with the approver's own listed key")
    return listed, private


def create(ledger: Ledger, pipeline: Pipeline, base: Path, run_dir: Path, which: str, by: str, key_path: Path,
           note: str | None = None, minutes: int | None = None, now: datetime | None = None) -> Path:
    """Sign an approval of the stage's latest revision with the approver's key and write it to ``approvals/``."""
    if which not in APPROVAL_STAGES:
        raise ApprovalError(f"--stage must be one of {', '.join(APPROVAL_STAGES)}, not {which!r}")
    stage = APPROVAL_STAGES[which]
    listed, private = _listed_key(pipeline, base, by, key_path)

    revision = ledger.latest(stage)
    if revision is None:
        raise ApprovalError(f"there is nothing to approve: the {stage} stage has not run")
    if revision.status != "waiting-approval":
        hint = {"approved": "it is already approved",
                "stale": "an input changed after it ran; run the pipeline again first",
                "failed": "it failed; fix what failed and run the pipeline again",
                "running": "it is still running"}.get(revision.status, "")
        raise ApprovalError(f"{stage} revision {revision.revision} is {revision.status}, not waiting for approval"
                            + (f": {hint}" if hint else ""))
    changed = changed_inputs(revision, {"pipeline": base, "run": run_dir})
    if changed:
        raise ApprovalError(f"{stage} revision {revision.revision} no longer matches its files ({', '.join(changed)} changed); "
                            "run the pipeline again before approving")
    target = approval_file(run_dir, stage, revision.revision)
    if target.exists():
        raise ApprovalError(f"{stage} revision {revision.revision} already has an approval ({target}); "
                            "it is recorded in the ledger on the next run")

    try:
        user, host = getpass.getuser(), socket.gethostname()
    except (OSError, KeyError):
        user, host = None, None
    unsigned = Approval(by=by, keyid=listed[by].keyid, signature="-", at=(now or datetime.now(timezone.utc)).replace(microsecond=0),
                        user=user, host=host, note=note, minutes=minutes,
                        approved=approved_files(ledger, stage, revision, pipeline.subject.spec))
    envelope = sign_envelope(payload(ledger.run, stage, revision.revision, unsigned), PAYLOAD_TYPE, private)
    _write_atomic(target, (json.dumps(envelope, indent=2) + "\n").encode("utf-8"))
    return target


def _verified(path: Path, listed: dict[str, Approver]) -> tuple[dict, str, str, bytes]:
    """The signed record in ``path``, its signer and signature, if it verifies with the listed key of the signer it names."""
    try:
        envelope = json.loads(path.read_text(encoding="utf-8"))
        record = json.loads(base64.b64decode(envelope["payload"]))
        by = record["by"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ApprovalError(f"{path.name} is not a signed record: {exc}") from exc
    if not isinstance(by, str) or by not in listed:
        raise ApprovalError(f"{path.name} is signed in the name of {by!r}, who is not a listed approver")
    try:
        signed = verify_envelope(envelope, PAYLOAD_TYPE, listed[by].public_key)
        record = json.loads(signed)
        signature = next(sig["sig"] for sig in envelope["signatures"] if isinstance(sig, dict) and sig.get("keyid") == listed[by].keyid)
    except FactoryError as exc:
        raise ApprovalError(f"{path.name} does not verify with the listed key of {by!r}: {exc}") from exc
    except (ValueError, KeyError, TypeError, StopIteration) as exc:
        raise ApprovalError(f"{path.name} is not a signed record: {exc}") from exc
    return record, by, signature, signed


def _read(path: Path, listed: dict[str, Approver]) -> tuple[dict, Approval]:
    """Verify one approval file against the listed approvers. Raises ApprovalError."""
    record, by, signature, signed = _verified(path, listed)
    try:
        fields = {k: v for k, v in record.items() if k not in ("format", "run", "stage", "revision")}
        approval = Approval(**fields, keyid=listed[by].keyid, signature=signature)
        canonical = payload(record["run"], record["stage"], record["revision"], approval)
    except (ValueError, KeyError, TypeError) as exc:  # signed, but not a record `approve` writes
        raise ApprovalError(f"{path.name} is signed but is not a valid approval record: {exc}") from exc
    if record.get("format") != APPROVAL_FORMAT or canonical != signed:
        raise ApprovalError(f"{path.name} is not in the form `agent-pipeline approve` writes")
    return record, approval


# --- Budget confirmations (ADR 0015 decision 7) ------------------------------------------


def budget_payload(run: str, event: Event) -> bytes:
    """The exact bytes an approver signs to confirm a budget."""
    data = event.model_dump(mode="json", exclude={"signature", "keyid"}, exclude_none=True)
    record = {"format": BUDGET_FORMAT, "run": run, **data}
    return json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def confirm_budget(ledger: Ledger, pipeline: Pipeline, base: Path, run_dir: Path, by: str, key_path: Path,
                   limit_eur: float, provider_cap_eur: float, note: str | None = None,
                   minutes: int | None = None, now: datetime | None = None) -> Path:
    """Sign a confirmation of the pipeline's budget for the next live behaviour run, and write it to ``approvals/``.

    It confirms exactly the pipeline's ``budget.limit_eur``: a confirmation cannot raise or lower the
    limit (there is no path for loosening a budget), and the provider cap is what the person states
    they have set at the provider.
    """
    behaviour = pipeline.behaviour()
    if behaviour is None:
        raise ApprovalError("the pipeline has no behaviour stage, so there is no budget to confirm")
    if behaviour.budget is None:
        raise ApprovalError("the pipeline sets no budget (behaviour.budget.limit_eur); add one to the pipeline file first")
    if abs(limit_eur - behaviour.budget.limit_eur) > 1e-9:
        raise ApprovalError(f"--limit-eur {limit_eur} is not the pipeline's limit {behaviour.budget.limit_eur}; "
                            "a confirmation confirms the limit in the pipeline file, which changes only with the file")
    if provider_cap_eur <= 0:
        raise ApprovalError("--provider-cap-eur must be the positive hard cap set at the provider")
    _, private = _listed_key(pipeline, base, by, key_path)
    # Full precision: whether it is newer than the last live run's start is decided on this time.
    at = now or datetime.now(timezone.utc)
    unsigned = Event(at=at, action="confirm-budget", by=by, keyid="-", signature="-", stage="behaviour",
                     limit_eur=limit_eur, provider_cap_eur=provider_cap_eur, note=note, minutes=minutes)
    envelope = sign_envelope(budget_payload(ledger.run, unsigned), PAYLOAD_TYPE, private)
    stem = f"{BUDGET_PREFIX}{at:%Y%m%dT%H%M%SZ}"
    target, n = run_dir / APPROVALS_DIR / f"{stem}.json", 1
    while target.exists():  # two confirmations within one second
        n += 1
        target = run_dir / APPROVALS_DIR / f"{stem}-{n}.json"
    _write_atomic(target, (json.dumps(envelope, indent=2) + "\n").encode("utf-8"))
    return target


def _read_budget(path: Path, listed: dict[str, Approver]) -> tuple[dict, Event]:
    record, by, signature, signed = _verified(path, listed)
    try:
        fields = {k: v for k, v in record.items() if k not in ("format", "run")}
        event = Event(**fields, keyid=listed[by].keyid, signature=signature)
        canonical = budget_payload(record["run"], event)
    except (ValueError, KeyError, TypeError) as exc:
        raise ApprovalError(f"{path.name} is signed but is not a valid budget confirmation: {exc}") from exc
    if (record.get("format") != BUDGET_FORMAT or event.action != "confirm-budget"
            or canonical != signed):
        raise ApprovalError(f"{path.name} is not in the form `agent-pipeline confirm-budget` writes")
    return record, event


def valid_confirmation(ledger: Ledger, limit_eur: float) -> Event | None:
    """The budget confirmation that allows the next live behaviour run, or None.

    It must confirm the pipeline's current limit and be newer than the start of the last live
    behaviour revision: each live run on a paid model needs its own confirmation.
    """
    # Every behaviour revision that is not a replay may have spent money, an interrupted one included.
    live = [r for r in ledger.stages.get("behaviour", []) if r.provenance != "replay" and r.started]
    after = max((r.started for r in live), default=None)
    for event in reversed(ledger.events):
        if event.action != "confirm-budget" or event.limit_eur is None:
            continue
        if abs(event.limit_eur - limit_eur) > 1e-9:
            continue
        if after is not None and event.at <= after:
            return None  # the newest matching confirmation is already used up, so every older one is too: not `continue`
        return event
    return None


def pending(run_dir: Path, ledger: Ledger) -> list[Path]:
    """Approval and budget confirmation files not yet recorded in the ledger."""
    folder = run_dir / APPROVALS_DIR
    if not folder.is_dir():
        return []
    out = []
    recorded_signatures = {e.signature for e in ledger.events if e.signature}
    for path in sorted(folder.glob("*.json")):
        if path.name.startswith(BUDGET_PREFIX):
            try:
                envelope = json.loads(path.read_text(encoding="utf-8"))
                signatures = {s.get("sig") for s in envelope.get("signatures", []) if isinstance(s, dict)}
            except (OSError, ValueError, AttributeError):
                signatures = set()
            if not signatures & recorded_signatures:
                out.append(path)
            continue
        stage, _, rev = path.stem.rpartition("-r")
        recorded = next((r for r in ledger.stages.get(stage, []) if str(r.revision) == rev), None)
        if recorded is None or recorded.approval is None:
            out.append(path)
    return out


def apply_pending(ledger: Ledger, pipeline: Pipeline, base: Path, run_dir: Path) -> list[str]:
    """Record every valid pending approval in the ledger; say what happened to each.

    A record that does not verify raises ApprovalError (the run stops: exit 2). A verified
    record whose revision is no longer waiting, or whose files changed, is not recorded:
    it no longer approves what is there.
    """
    from agent_spec.ledger import record_approval

    files = pending(run_dir, ledger)
    if not files:
        return []
    listed = approvers(pipeline, base)
    lines = []
    for path in files:
        if path.name.startswith(BUDGET_PREFIX):
            record, event = _read_budget(path, listed)
            if record["run"] != ledger.run:
                raise ApprovalError(f"{path.name} confirms a budget for run {record['run']!r}, not this run {ledger.run!r}")
            ledger.events.append(event)
            lines.append(f"budget: {event.by} confirmed {event.limit_eur:.2f} EUR (provider cap {event.provider_cap_eur:.2f} EUR) "
                         f"at {event.at:%Y-%m-%d %H:%M} UTC (signature verified)")
            continue
        record, approval = _read(path, listed)
        stage, number = record["stage"], record["revision"]
        latest = ledger.latest(stage)
        if record["run"] != ledger.run:
            raise ApprovalError(f"{path.name} approves run {record['run']!r}, not this run {ledger.run!r}")
        if latest is None or latest.revision != number or latest.status != "waiting-approval":
            state = f"revision {latest.revision} is {latest.status}" if latest else "the stage has not run"
            lines.append(f"{stage}: the approval of revision {number} by {approval.by} is not recorded: {state}")
            continue
        changed = [e.path for e in approval.approved if not _current(e, base, run_dir)]
        if changed:
            lines.append(f"{stage}: the approval of revision {number} by {approval.by} is not recorded: "
                         f"{', '.join(changed)} changed after it was approved")
            continue
        record_approval(ledger, stage, approval)
        ledger.events.append(Event(at=approval.at, action="approve", by=approval.by, keyid=approval.keyid,
                                   signature=approval.signature, stage=stage, revision=number,
                                   minutes=approval.minutes, note=approval.note))
        lines.append(f"{stage}: revision {number} approved by {approval.by} at {approval.at:%Y-%m-%d %H:%M} UTC (signature verified)")
    return lines


def _current(entry: FileDigest, base: Path, run_dir: Path) -> bool:
    from agent_spec.ledger import is_current

    return is_current(entry, {"pipeline": base, "run": run_dir})


def describe_pending(run_dir: Path, ledger: Ledger) -> list[str]:
    """For ``status``: approval files waiting to be recorded, without verifying them (``run`` does that)."""
    lines = []
    for path in pending(run_dir, ledger):
        try:
            record = json.loads(base64.b64decode(json.loads(path.read_text(encoding="utf-8"))["payload"]))
            if record.get("format") == BUDGET_FORMAT:
                lines.append(f"budget: confirmation of {record['limit_eur']} EUR by {record['by']} at {record['at']}, "
                             "recorded and verified on the next `agent-pipeline run`")
                continue
            lines.append(f"{record['stage']} revision {record['revision']}: approval by {record['by']} at {record['at']}, "
                         "recorded and verified on the next `agent-pipeline run`")
        except (OSError, ValueError, KeyError, TypeError):
            lines.append(f"{path.name}: not a readable approval record")
    return lines


def pipeline_pointer(run_dir: Path) -> Path | None:
    pointer = run_dir / POINTER_FILE
    if not pointer.is_file():
        return None
    return Path(pointer.read_text(encoding="utf-8").strip())


def write_pointer(run_dir: Path, pipeline_path: Path) -> None:
    _write_atomic(run_dir / POINTER_FILE, (str(pipeline_path.resolve()) + "\n").encode("utf-8"))


def check_pipeline_digest(ledger: Ledger, pipeline_path: Path) -> None:
    if digest(pipeline_path.name, pipeline_path.parent).sha256 != ledger.pipeline.sha256:
        raise ApprovalError(f"{pipeline_path} has changed since the last run; run the pipeline again before approving")
