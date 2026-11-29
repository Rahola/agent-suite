"""The run ledger, v0.1 (ADR 0015): the state and the evidence of one pipeline run.

A ledger is one JSON document, ``ledger.json``, in the run directory. The
runner (the ``agent-pipeline`` package) writes it through this module and
nothing else. This module knows the format, digests, the stale rule and safe
writing. It does not sign: making and checking signatures is the runner's job,
and here they are only stored.

The rules this module enforces:

- Every input, output and approved file is recorded with its sha256. A stage's
  result is valid only for those digests (the stale rule, ADR 0015 decision 4).
- A finished revision is never changed, except for the status transitions the
  ADR allows (an approval, or becoming stale). A new revision is added instead.
  ``write_ledger`` checks this against the file it replaces.
- Paths are relative, and never leave their base directory.
- Values of credential-like environment variables are never written.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Iterable, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .formats import LEDGER_FORMAT  # noqa: E402
LEDGER_FILE = "ledger.json"

# The stages of the first slice, in order. Later slices add stages before and after them.
STAGE_ORDER = ("static", "build", "behaviour")

StageStatus = Literal["not-run", "running", "passed", "failed", "waiting-approval", "approved", "stale"]
RunStatus = Literal["running", "waiting-approval", "failed", "needs-revision", "budget-exhausted", "done"]
Base = Literal["pipeline", "run"]

FINISHED = {"passed", "failed", "waiting-approval", "approved", "stale"}

# Status changes allowed on a finished revision. Everything else about it is frozen.
_ALLOWED_TRANSITIONS = {
    ("waiting-approval", "approved"),
    ("waiting-approval", "stale"),
    ("passed", "stale"),
    ("approved", "stale"),
    ("failed", "stale"),
}

_SHA256 = r"^[0-9a-f]{64}$"
_SECRET_NAME = re.compile(r"(KEY|TOKEN|SECRET|PASSWORD|PASSPHRASE|CREDENTIAL)", re.IGNORECASE)
_MIN_SECRET_LEN = 8


class LedgerError(ValueError):
    """The ledger is invalid, or an operation would break one of its rules."""


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class FileDigest(_Strict):
    """A file or directory and its sha256. ``base`` says what the path is relative to."""

    path: str
    sha256: str = Field(pattern=_SHA256)
    base: Base = "pipeline"

    @field_validator("path")
    @classmethod
    def _relative(cls, value: str) -> str:
        if not value or "\\" in value:
            raise ValueError("path must be a non-empty relative POSIX path")
        p = PurePosixPath(value)
        if p.is_absolute() or ".." in p.parts:
            raise ValueError(f"path must be relative and stay inside its base directory: {value!r}")
        return value


class Check(_Strict):
    command: str
    exit: int
    findings: list[str] = []


class DomainResult(_Strict):
    passed: int = Field(ge=0)
    runs: int = Field(ge=0)
    threshold: float | None = Field(default=None, ge=0.0, le=1.0)


class Price(_Strict):
    """EUR per million tokens, as the provider profile set it when the run was counted."""

    input: float = Field(ge=0.0)
    output: float = Field(ge=0.0)


class Cost(_Strict):
    """What a behaviour revision used, and what its EUR figure was computed from (#38).

    ``profile``, ``access``, ``price`` and ``providers_sha256`` say which provider profile the run
    used and at which price it was counted, so two runs with different profiles or prices can be
    told apart. No credential is recorded: profiles refer to them by environment variable name only.
    """

    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    eur: float | None = Field(default=None, ge=0.0)  # None for subscriptions and local models, and for replays
    profile: str | None = Field(default=None, description="The provider profile the model reference resolved to")
    access: Literal["api", "local", "subscription"] | None = None
    price: Price | None = Field(default=None, description="The price the EUR figure was computed with; None when not counted in EUR")
    providers_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$",
                                         description="sha256 of the provider config file the run used, when there was one")


class Approval(_Strict):
    """A person's approval of one revision. The runner signs it with the approver's key (ADR 0015 decision 10)."""

    by: str = Field(min_length=1)
    keyid: str = Field(min_length=1)
    signature: str = Field(min_length=1)
    at: datetime
    user: str | None = None
    host: str | None = None
    note: str | None = None
    minutes: int | None = Field(default=None, ge=0)
    approved: list[FileDigest] = Field(min_length=1)


class Event(_Strict):
    """A human action, with its time: what G2 is measured from (decision 11)."""

    at: datetime
    action: Literal["approve", "confirm-budget", "decision"]
    by: str = Field(min_length=1)
    keyid: str | None = None
    signature: str | None = None
    stage: str | None = None
    revision: int | None = Field(default=None, ge=1)
    limit_eur: float | None = Field(default=None, ge=0.0)
    provider_cap_eur: float | None = Field(default=None, ge=0.0)
    minutes: int | None = Field(default=None, ge=0)
    note: str | None = None

    @model_validator(mode="after")
    def _signed(self) -> "Event":
        if self.action in ("approve", "confirm-budget") and not (self.keyid and self.signature):
            raise ValueError(f"the {self.action} event must carry keyid and signature")
        if self.action == "confirm-budget" and self.limit_eur is None:
            raise ValueError("a confirm-budget event must carry limit_eur")
        return self


class Revision(_Strict):
    revision: int = Field(ge=1)
    status: StageStatus
    started: datetime | None = None
    finished: datetime | None = None
    inputs: list[FileDigest] = []
    outputs: list[FileDigest] = []
    checks: list[Check] = []
    model: str | None = None
    provenance: Literal["live", "replay"] | None = None
    repeats: int | None = Field(default=None, ge=1)
    results: dict[str, DomainResult] = {}
    cost: Cost | None = None
    evidence: list[FileDigest] = []
    approval: Approval | None = None
    note: str | None = None

    @model_validator(mode="after")
    def _consistent(self) -> "Revision":
        if self.status == "approved" and self.approval is None:
            raise ValueError("an approved revision must carry its approval")
        if self.approval is not None and self.status not in ("approved", "stale"):
            raise ValueError(f"a revision with status {self.status!r} cannot carry an approval")
        return self


class Ledger(_Strict):
    format: Literal[LEDGER_FORMAT] = LEDGER_FORMAT
    run: str = Field(min_length=1)
    pipeline: FileDigest
    subject: str = Field(min_length=1)
    status: RunStatus = "running"
    stages: dict[str, list[Revision]] = {}
    events: list[Event] = []

    @field_validator("stages")
    @classmethod
    def _numbered(cls, stages: dict[str, list[Revision]]) -> dict[str, list[Revision]]:
        for name, revisions in stages.items():
            if not re.fullmatch(r"[a-z][a-z0-9-]*", name):
                raise ValueError(f"stage name {name!r} must be lower case letters, digits and hyphens")
            numbers = [r.revision for r in revisions]
            if numbers != list(range(1, len(numbers) + 1)):
                raise ValueError(f"stage {name!r}: revisions must be numbered 1, 2, … in order, got {numbers}")
            if any(r.status == "running" for r in revisions[:-1]):
                raise ValueError(f"stage {name!r}: only the latest revision can be running")
        return stages

    def latest(self, stage: str) -> Revision | None:
        revisions = self.stages.get(stage) or []
        return revisions[-1] if revisions else None


def ledger_json_schema() -> dict:
    schema = Ledger.model_json_schema()
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    schema["title"] = "Run ledger v0.1"
    return schema


# --- Digests -------------------------------------------------------------------


def path_sha256(path: str | Path) -> str:
    """The sha256 of a file's bytes, or of a directory's sorted relative paths and file digests.

    A directory's digest does not depend on the file system's order or on modification times.
    """
    path = Path(path)
    if path.is_file():
        return hashlib.sha256(path.read_bytes()).hexdigest()
    if path.is_dir():
        entries = {
            p.relative_to(path).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in path.rglob("*")
            if p.is_file()
        }
        payload = json.dumps(dict(sorted(entries.items())), ensure_ascii=False, separators=(",", ":"))
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()
    raise LedgerError(f"cannot digest {path}: no such file or directory")


def digest(path: str | Path, base_dir: str | Path, base: Base = "pipeline") -> FileDigest:
    """Record ``path`` relative to ``base_dir``. Refuses a path outside it."""
    base_dir = Path(base_dir).resolve()
    full = Path(path)
    full = (full if full.is_absolute() else base_dir / full).resolve()
    try:
        rel = full.relative_to(base_dir).as_posix()
    except ValueError:
        raise LedgerError(f"{path} is outside its base directory {base_dir}") from None
    return FileDigest(path=rel, sha256=path_sha256(full), base=base)


def is_current(entry: FileDigest, bases: dict[str, str | Path]) -> bool:
    """True when the file still exists and has the recorded digest."""
    target = Path(bases[entry.base]) / entry.path
    try:
        return path_sha256(target) == entry.sha256
    except LedgerError:
        return False


# --- Operations ----------------------------------------------------------------


def new_ledger(run: str, pipeline: FileDigest, subject: str) -> Ledger:
    return Ledger(run=run, pipeline=pipeline, subject=subject)


def start_revision(ledger: Ledger, stage: str, inputs: Iterable[FileDigest], now: datetime | None = None) -> Revision:
    """Add a new revision of ``stage``, status ``running``. Earlier revisions are kept as they are."""
    latest = ledger.latest(stage)
    if latest is not None and latest.status == "running":
        raise LedgerError(f"stage {stage!r} already has a running revision ({latest.revision})")
    revision = Revision(
        revision=(latest.revision + 1) if latest else 1,
        status="running",
        started=now or _now(),
        inputs=list(inputs),
    )
    ledger.stages.setdefault(stage, []).append(revision)
    return revision


def finish_revision(
    ledger: Ledger,
    stage: str,
    status: Literal["passed", "failed", "waiting-approval"],
    now: datetime | None = None,
    **fields: Any,
) -> Revision:
    """Finish the running revision of ``stage``. After this, the revision is frozen."""
    latest = ledger.latest(stage)
    if latest is None or latest.status != "running":
        raise LedgerError(f"stage {stage!r} has no running revision to finish")
    if status not in ("passed", "failed", "waiting-approval"):
        raise LedgerError(f"a revision cannot finish as {status!r}")
    data = latest.model_dump()
    data.update(fields)
    data.update(status=status, finished=now or _now())
    finished = Revision.model_validate(data)
    ledger.stages[stage][-1] = finished
    return finished


def record_approval(ledger: Ledger, stage: str, approval: Approval) -> Revision:
    """Mark the latest revision of ``stage`` approved. It must be waiting for approval.

    The caller (the runner) has already checked the signature and that the approved digests are current.
    """
    latest = ledger.latest(stage)
    if latest is None or latest.status != "waiting-approval":
        status = latest.status if latest else "not-run"
        raise LedgerError(f"stage {stage!r} is {status}, not waiting for approval")
    data = latest.model_dump()
    data.update(status="approved", approval=approval.model_dump())
    approved = Revision.model_validate(data)
    ledger.stages[stage][-1] = approved
    return approved


def mark_stale(ledger: Ledger, stage: str) -> bool:
    """Mark the latest finished revision of ``stage`` stale. Returns False when there was nothing to mark."""
    latest = ledger.latest(stage)
    if latest is None or latest.status in ("stale", "running", "not-run"):
        return False
    data = latest.model_dump()
    data["status"] = "stale"
    ledger.stages[stage][-1] = Revision.model_validate(data)
    return True


def changed_inputs(revision: Revision, bases: dict[str, str | Path]) -> list[str]:
    """Paths whose current digest differs from the recorded one (inputs, outputs, evidence and approved files)."""
    entries = [*revision.inputs, *revision.outputs, *revision.evidence]
    if revision.approval is not None:
        entries += revision.approval.approved
    return [e.path for e in entries if not is_current(e, bases)]


def refresh_staleness(
    ledger: Ledger,
    bases: dict[str, str | Path],
    order: Iterable[str] = STAGE_ORDER,
) -> list[str]:
    """Apply the stale rule. Returns the stages marked stale by this call.

    Walking the stages in ``order``: the first stage whose recorded files changed, or
    which is already stale, makes itself and every later stage stale, approvals included.
    ``bases`` maps ``"pipeline"`` and ``"run"`` to their directories.
    """
    marked: list[str] = []
    cascading = False
    for stage in order:
        latest = ledger.latest(stage)
        if latest is None or latest.status in ("running", "not-run"):
            continue
        if not cascading and (latest.status == "stale" or changed_inputs(latest, bases)):
            cascading = True
        if cascading and mark_stale(ledger, stage):
            marked.append(stage)
    return marked


def add_event(ledger: Ledger, event: Event) -> None:
    ledger.events.append(event)


# --- Reading and writing ---------------------------------------------------------


def load_ledger(path: str | Path) -> Ledger:
    """Read and validate a ledger from the run directory or the ledger's own ``.json`` path."""
    path = ledger_path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise LedgerError(f"no ledger at {path}") from None
    except json.JSONDecodeError as exc:
        raise LedgerError(f"{path} is not valid JSON: {exc}") from exc
    try:
        return Ledger.model_validate(data)
    except ValueError as exc:
        raise LedgerError(f"{path} is not a valid run ledger: {exc}") from exc


def ledger_text(ledger: Ledger) -> str:
    """The exact bytes written to ``ledger.json``. The runner signs these."""
    data = ledger.model_dump(mode="json", exclude_none=True)
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def _secret_values() -> list[str]:
    return [v for k, v in os.environ.items() if _SECRET_NAME.search(k) and len(v) >= _MIN_SECRET_LEN]


def _check_history(old: Ledger, new: Ledger) -> None:
    """A finished revision may only change by an allowed status transition. Nothing is removed."""
    if (old.run, old.subject) != (new.run, new.subject):
        raise LedgerError("the run id and the subject of a ledger cannot change")
    if new.events[: len(old.events)] != old.events:
        raise LedgerError("events can only be added, never changed or removed")
    for stage, old_revisions in old.stages.items():
        new_revisions = new.stages.get(stage, [])
        if len(new_revisions) < len(old_revisions):
            raise LedgerError(f"stage {stage!r}: revisions cannot be removed")
        for before, after in zip(old_revisions, new_revisions):
            if before.status not in FINISHED:
                continue
            if before == after:
                continue
            if before.status != after.status and (before.status, after.status) not in _ALLOWED_TRANSITIONS:
                raise LedgerError(
                    f"stage {stage!r} revision {before.revision} is finished and cannot change "
                    f"from {before.status!r} to {after.status!r}"
                )
            rest_before = before.model_dump(exclude={"status", "approval"})
            rest_after = after.model_dump(exclude={"status", "approval"})
            if rest_before != rest_after:
                raise LedgerError(f"stage {stage!r} revision {before.revision} is finished and cannot be edited")
            if before.approval is not None and after.approval != before.approval:
                raise LedgerError(f"stage {stage!r} revision {before.revision}: an approval cannot be changed")


def ledger_path(path: str | Path) -> Path:
    """The ledger file for ``path``: either the run directory or the ledger's own ``.json`` path.

    A path with any other suffix is refused, so that ``run/ledger.txt`` is never taken for a directory.
    """
    path = Path(path)
    if path.is_dir() or not path.suffix:
        return path / LEDGER_FILE
    if path.suffix != ".json":
        raise LedgerError(f"{path}: give the run directory or a .json ledger path")
    return path


def write_ledger(ledger: Ledger, path: str | Path) -> Path:
    """Validate and write the ledger atomically. Returns the path written.

    ``path`` is the run directory (the ledger is written as ``ledger.json`` in it) or the
    ledger's own ``.json`` path. Refuses when the write would change a finished revision of
    the ledger it replaces, or when the text would contain the value of a credential-like
    environment variable.
    """
    path = ledger_path(path)
    ledger = Ledger.model_validate(ledger.model_dump())
    if path.exists():
        _check_history(load_ledger(path), ledger)
    text = ledger_text(ledger)
    for value in _secret_values():
        if value in text:
            raise LedgerError("refusing to write the ledger: it contains the value of a credential environment variable")
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".ledger-", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return path
