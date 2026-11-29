"""Human approval for tools granted with ``requires_approval: true`` (ADR 0018).

The run never waits for a person. A call that needs approval is held: the runtime records an
approval request with the exact tool and arguments, tells the model the call has not run, and
the run goes on. A person with the approver token sees the request as the runtime will execute
it and approves or denies it. On approval the runtime executes that exact call once, after
checking the grant again. Nothing the model says can change what is executed, and the model's
own explanation is shown to the approver only as untrusted text.

Every request and decision is appended to an audit log whose lines are chained by sha256, so a
removed or edited line breaks the chain.
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import threading
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from agent_spec import AgentSpec, ToolCall

from .policy import PolicyEnforcer
from .tools import ToolRegistry

STATUSES = ("pending", "approved", "denied", "expired", "failed")
LOG_FILE = "approvals.log"


def call_digest(name: str, arguments: dict[str, Any]) -> str:
    """What an approval is bound to: the tool and its exact arguments."""
    payload = json.dumps({"tool": name, "arguments": arguments}, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


@dataclass
class ApprovalRequest:
    id: str
    agent: str
    bundle_digest: str
    task: str
    tool: str
    tool_description: str
    arguments: dict[str, Any]
    digest: str
    model_text: str  # what the model said in the turn that made the call: untrusted
    created: str
    expires: str
    status: str = "pending"
    decided_by: str = ""
    decided_at: str = ""
    note: str = ""
    result: str = ""
    error: str = ""

    def view(self) -> dict[str, Any]:
        return asdict(self)


class ApprovalError(ValueError):
    """The request cannot be decided: unknown, already decided, expired, or the decision is malformed."""


@dataclass
class ApprovalQueue:
    """Pending and decided approval requests of one agent; in memory, or in ``directory`` when given."""

    spec: AgentSpec
    registry: ToolRegistry
    bundle_digest: str = ""
    directory: Path | None = None
    ttl: timedelta = timedelta(hours=24)
    max_pending: int = 20
    _requests: dict[str, ApprovalRequest] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def __post_init__(self) -> None:
        if self.directory is not None:
            self.directory = Path(self.directory)
            self.directory.mkdir(parents=True, exist_ok=True)
            for path in sorted(self.directory.glob("req-*.json")):
                req = ApprovalRequest(**json.loads(path.read_text(encoding="utf-8")))
                self._requests[req.id] = req

    # --- the run side -----------------------------------------------------------------------

    def request(self, call: ToolCall, task: str, model_text: str) -> ApprovalRequest | None:
        """Hold ``call`` for a person. None when the queue is full: the call is then simply denied."""
        with self._lock:
            self._expire()
            if sum(r.status == "pending" for r in self._requests.values()) >= self.max_pending:
                return None
            tool = self.registry.get(call.name)
            now = _now()
            req = ApprovalRequest(
                id="apr-" + secrets.token_hex(12), agent=self.spec.metadata.name, bundle_digest=self.bundle_digest,
                task=task, tool=call.name, tool_description=tool.description if tool else "",
                arguments=dict(call.arguments), digest=call_digest(call.name, call.arguments), model_text=model_text,
                created=now.isoformat(), expires=(now + self.ttl).isoformat())
            self._requests[req.id] = req
            self._save(req, "requested")
            return req

    # --- the approver side ------------------------------------------------------------------

    def list(self, status: str | None = None) -> list[ApprovalRequest]:
        with self._lock:
            self._expire()
            return [r for r in sorted(self._requests.values(), key=lambda r: r.created) if status in (None, r.status)]

    def get(self, request_id: str) -> ApprovalRequest:
        with self._lock:
            self._expire()
            req = self._requests.get(request_id)
            if req is None:
                raise ApprovalError(f"no approval request {request_id}")
            return req

    def decide(self, request_id: str, decision: str, by: str, note: str = "", digest: str | None = None) -> ApprovalRequest:
        """Approve or deny. To approve, ``digest`` must be the digest of the call the approver was shown.

        Required here, at the trust boundary, rather than left to the client (review of #55). On
        approval the held call is executed exactly once, after the grant is checked again.
        """
        if decision not in ("approve", "deny"):
            raise ApprovalError("decision must be approve or deny")
        if not by.strip():
            raise ApprovalError("say who decides (by)")
        with self._lock:
            self._expire()
            req = self._requests.get(request_id)
            if req is None:
                raise ApprovalError(f"no approval request {request_id}")
            if req.status != "pending":
                raise ApprovalError(f"{request_id} is {req.status}, not pending")
            if decision == "approve" and not digest:
                raise ApprovalError("approving needs the digest of the call you were shown (agent-factory approvals show)")
            if digest is not None and digest != req.digest:
                raise ApprovalError(f"{request_id} is for {req.digest}, not {digest}: look at the request again")
            if req.digest != call_digest(req.tool, req.arguments) or not self._logged(req):
                raise ApprovalError(f"{request_id} does not match what was requested; it was changed after it was made")
            req.decided_by, req.decided_at, req.note = by.strip(), _now().isoformat(), note
            if decision == "deny":
                req.status = "denied"
            else:
                self._execute(req)
            self._save(req, req.status)
            return req

    def _execute(self, req: ApprovalRequest) -> None:
        call = ToolCall("approved-" + req.id, req.tool, dict(req.arguments))
        # The grant is checked again as it stands now; only this exact call counts as approved.
        decision = PolicyEnforcer(self.spec, approver=lambda c: call_digest(c.name, c.arguments) == req.digest).check(call)
        tool = self.registry.get(req.tool)
        if not decision.allowed or tool is None:
            req.status, req.error = "failed", decision.reason or f"unknown tool {req.tool}"
            return
        try:
            req.result, req.status = str(tool.fn(**req.arguments)), "approved"
        except Exception as exc:  # a tool error is recorded, not raised to the approver's request
            req.status, req.error = "failed", f"{type(exc).__name__}: {exc}"

    def _expire(self) -> None:
        now = _now().isoformat()
        for req in self._requests.values():
            if req.status == "pending" and req.expires <= now:
                req.status = "expired"
                self._save(req, "expired")

    def _logged(self, req: ApprovalRequest) -> bool:
        """With a directory: the request's digest is the one the audit log recorded when it was made."""
        if self.directory is None:
            return True
        log = self.directory / LOG_FILE
        lines = log.read_text(encoding="utf-8").splitlines() if log.is_file() else []
        return any(e.get("id") == req.id and e.get("event") == "requested" and e.get("digest") == req.digest
                   for e in (json.loads(line) for line in lines if line.startswith("{")))

    # --- storage ----------------------------------------------------------------------------

    def _save(self, req: ApprovalRequest, event: str) -> None:
        if self.directory is None:
            return
        path = self.directory / f"req-{req.id}.json"
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(req.view(), ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, path)
        log = self.directory / LOG_FILE
        previous = _last_hash(log)
        entry = {"at": _now().isoformat(), "event": event, "id": req.id, "tool": req.tool, "digest": req.digest,
                 "by": req.decided_by, "status": req.status, "prev": previous}
        line = json.dumps(entry, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        with log.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")


def _last_hash(log: Path) -> str:
    if not log.is_file():
        return ""
    lines = log.read_text(encoding="utf-8").splitlines()
    return hashlib.sha256(lines[-1].encode("utf-8")).hexdigest() if lines else ""


def verify_log(directory: str | Path) -> list[str]:
    """Problems in the audit log's chain. Empty: no line was removed, edited or reordered."""
    log = Path(directory) / LOG_FILE
    if not log.is_file():
        return []
    problems, previous = [], ""
    for n, line in enumerate(log.read_text(encoding="utf-8").splitlines(), 1):
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            problems.append(f"line {n} is not JSON")
            previous = hashlib.sha256(line.encode("utf-8")).hexdigest()
            continue
        if entry.get("prev") != previous:
            problems.append(f"line {n} does not follow line {n - 1}: the log was changed")
        previous = hashlib.sha256(line.encode("utf-8")).hexdigest()
    return problems
