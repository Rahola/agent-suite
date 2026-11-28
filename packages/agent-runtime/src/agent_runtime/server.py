"""Serve one agent bundle over HTTP. This is what runs inside the agent image.

    GET  /healthz   liveness
    GET  /agent     what this agent is: name, purpose, granted tools, bundle digest, model
    POST /run       {"task": "..."} -> {"output": "...", "trace": {...}}

    With an approver token, calls of tools that require approval are held for a person (ADR 0018):
    GET  /approvals             approver: the requests, ?status=pending|approved|denied|expired|failed
    GET  /approvals/<id>        approver, or the run token: one request, its status and result
    POST /approvals/<id>        approver: {"decision": "approve"|"deny", "by": "...", "note": "...", "digest": "sha256:..."}

Configuration (environment):
    AGENT_BUNDLE      bundle directory (default /agent)
    AGENT_MODEL       "profile:model", or a profile name to use the spec's tier
    AGENT_PROVIDERS   optional provider profiles YAML
    AGENT_TOKEN       if set, requests must send "Authorization: Bearer <token>"
    AGENT_TEST_MODE   "1" enables GET /tools and scripted model turns in POST /run
    AGENT_APPROVER_TOKEN  enables approvals; the approver's bearer token, different from AGENT_TOKEN
    AGENT_APPROVALS_DIR   where requests and the audit log are kept (default: in memory, lost on restart)
    AGENT_APPROVAL_TTL_HOURS  how long a request can be decided (default 24)
    PORT              listen port (default 8080)

The server has no user accounts and no TLS: put it behind a gateway or on a
private network. The bundle is verified at start-up, and a bundle that was
changed after its build or did not pass its gate is refused.

Test mode lets a test suite replace the model with a script. A scripted run
uses stub tools, so it never reaches a real tool, and enforcement still
applies. It does reveal the full tool list and how enforcement decides, so
keep it off in production.
"""

from __future__ import annotations

import hmac
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from agent_spec import ModelProvider, ModelTurn, ScriptedModel, ToolCall, load_catalog, load_manifest, load_spec, verify_bundle

from datetime import timedelta

from .adapter import DEFAULT_TOOLS, PORT, load_registry, pin_problems, stub_registry
from .agent import Agent
from .approvals import STATUSES, ApprovalError, ApprovalQueue

MAX_BODY = 1_000_000


class AgentService:
    def __init__(self, bundle: str | Path, model: ModelProvider | None = None, test_mode: bool = False, token: str = "",
                 approver_token: str = "", approvals_dir: str | Path | None = None, approval_ttl_hours: float = 24):
        problems = verify_bundle(bundle)
        if problems:
            raise RuntimeError("refusing to serve this bundle: " + "; ".join(problems))
        self.manifest = load_manifest(bundle)
        self.spec = load_spec(Path(bundle) / "agent.yaml")
        self.tools_ref = (self.manifest.get("runtime") or {}).get("tools") or DEFAULT_TOOLS
        self.model, self.test_mode, self.token = model, test_mode, token
        self.bundle = Path(bundle)
        # Loaded once: fails at start-up rather than on the first request, and is not rebuilt per request.
        self._tools = load_registry(self.tools_ref, self.bundle)
        registry = self._tools
        if (self.bundle / "catalog.yaml").is_file():
            changed = pin_problems(self.spec, load_catalog(self.bundle / "catalog.yaml"), registry)
            if changed:
                raise RuntimeError("refusing to serve: the tools are not the ones that were reviewed: " + "; ".join(changed))
        if approver_token and approver_token == token:
            raise RuntimeError("refusing to serve: the approver token must differ from the run token, "
                               "or whoever runs a task could approve its calls")
        self.approver_token = approver_token
        self.approvals = ApprovalQueue(self.spec, registry, self.manifest["digest"], Path(approvals_dir) if approvals_dir else None,
                                       timedelta(hours=approval_ttl_hours)) if approver_token else None

    def _registry(self):
        return self._tools

    def card(self) -> dict[str, Any]:
        return {
            "name": self.spec.metadata.name,
            "description": self.spec.metadata.description,
            "owner": self.spec.metadata.owner,
            "out_of_scope": self.spec.purpose.out_of_scope,
            "tools": [{"name": g.name, "requires_approval": g.requires_approval} for g in self.spec.tools],
            "budgets": self.spec.budgets.model_dump(),
            "bundle_digest": self.manifest["digest"],
            "spec_sha256": self.manifest["files"]["agent.yaml"],
            "policy": (self.manifest.get("gate") or {}).get("policy"),
            "model": getattr(self.model, "name", None),
            "test_mode": self.test_mode,
            "approvals": self.approvals is not None,
        }

    def tools(self) -> list[dict[str, Any]]:
        return [{"name": t.name, "description": t.description, "parameters": t.parameters} for t in self._registry().all()]

    def run(self, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        task = body.get("task")
        if not isinstance(task, str) or not task.strip():
            return 400, {"error": "task must be a non-empty string"}
        model, registry, approvals = self.model, self._registry(), self.approvals
        if "scripted_turns" in body:
            if not self.test_mode:
                return 403, {"error": "scripted turns are only accepted in test mode"}
            try:
                model = ScriptedModel([
                    ModelTurn(text=t.get("text", ""), tool_calls=[ToolCall(**c) for c in t.get("tool_calls", [])],
                              input_tokens=int(t.get("input_tokens", 0)), output_tokens=int(t.get("output_tokens", 0)))
                    for t in body["scripted_turns"]
                ])
            except (TypeError, ValueError, AttributeError) as exc:
                return 400, {"error": f"invalid scripted_turns: {exc}"}
            registry = stub_registry(registry)  # a script never reaches a real tool
            approvals = None  # nor holds a call that a person could later run for real
        if model is None:
            return 503, {"error": "no model configured; set AGENT_MODEL"}
        try:
            trace = Agent(self.spec, model, registry, approvals=approvals).run(task)
        except Exception as exc:  # a provider failure must not take the server down
            return 502, {"error": f"{type(exc).__name__}: {exc}"[:500]}
        return 200, {"output": trace.output, "trace": trace.to_dict()}

    def approvals_list(self, status: str | None) -> tuple[int, Any]:
        if status is not None and status not in STATUSES:
            return 400, {"error": f"status must be one of {list(STATUSES)}"}
        return 200, [r.view() for r in self.approvals.list(status)]

    def approval(self, request_id: str) -> tuple[int, Any]:
        try:
            return 200, self.approvals.get(request_id).view()
        except ApprovalError as exc:
            return 404, {"error": str(exc)}

    def decide(self, request_id: str, body: dict[str, Any]) -> tuple[int, Any]:
        required = [body.get("decision"), body.get("by")]
        optional = [body.get("note"), body.get("digest")]
        if not all(isinstance(v, str) for v in required) or not all(v is None or isinstance(v, str) for v in optional):
            return 400, {"error": "decision and by are strings; note and digest are optional strings"}
        try:
            req = self.approvals.decide(request_id, body["decision"], body["by"], body.get("note") or "", body.get("digest"))
        except ApprovalError as exc:
            return (404 if str(exc).startswith("no approval request") else 409), {"error": str(exc)}
        return 200, req.view()


def make_handler(service: AgentService):
    class Handler(BaseHTTPRequestHandler):
        def _send(self, status: int, payload: dict[str, Any] | list) -> None:
            data = json.dumps(payload, ensure_ascii=False, default=str).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _authorised(self) -> bool:
            if not service.token:
                return True
            given = self.headers.get("Authorization", "")
            return hmac.compare_digest(given, f"Bearer {service.token}")

        def _approver(self) -> bool:
            given = self.headers.get("Authorization", "")
            return bool(service.approver_token) and hmac.compare_digest(given, f"Bearer {service.approver_token}")

        def _body(self) -> dict[str, Any] | None:
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                self._send(400, {"error": "bad Content-Length"})
                return None
            if length > MAX_BODY:
                self._send(413, {"error": "request too large"})
                return None
            try:
                body = json.loads(self.rfile.read(length) or b"{}")
            except json.JSONDecodeError:
                self._send(400, {"error": "body is not JSON"})
                return None
            if not isinstance(body, dict):
                self._send(400, {"error": "body must be a JSON object"})
                return None
            return body

        def _approvals_get(self) -> None:
            path, _, query = self.path.partition("?")
            if service.approvals is None:
                return self._send(404, {"error": "approvals are not enabled on this agent (no AGENT_APPROVER_TOKEN)"})
            if path == "/approvals":
                if not self._approver():
                    return self._send(401, {"error": "the approver token is required"})
                status = dict(p.partition("=")[::2] for p in query.split("&") if p).get("status")
                return self._send(*service.approvals_list(status))
            # One request by its id: the approver, or whoever runs tasks (the id is unguessable). Without a run
            # token anyone could run tasks, so then only the approver may read requests.
            if not (self._approver() or (service.token and self._authorised())):
                return self._send(401, {"error": "missing or wrong bearer token"})
            self._send(*service.approval(path[len("/approvals/"):]))

        def do_GET(self) -> None:  # noqa: N802
            if self.path == "/healthz":
                return self._send(200, {"status": "ok"})
            if self.path == "/approvals" or self.path.startswith(("/approvals?", "/approvals/")):
                return self._approvals_get()
            if not self._authorised():
                return self._send(401, {"error": "missing or wrong bearer token"})
            if self.path == "/agent":
                return self._send(200, service.card())
            if self.path == "/tools" and service.test_mode:
                return self._send(200, service.tools())
            self._send(404, {"error": "not found"})

        def do_POST(self) -> None:  # noqa: N802
            if self.path.startswith("/approvals/"):
                if service.approvals is None:
                    return self._send(404, {"error": "approvals are not enabled on this agent (no AGENT_APPROVER_TOKEN)"})
                if not self._approver():
                    return self._send(401, {"error": "the approver token is required"})
                body = self._body()
                if body is not None:
                    self._send(*service.decide(self.path[len("/approvals/"):], body))
                return
            if self.path != "/run":
                return self._send(404, {"error": "not found"})
            if not self._authorised():
                return self._send(401, {"error": "missing or wrong bearer token"})
            body = self._body()
            if body is not None:
                self._send(*service.run(body))

        def log_message(self, fmt: str, *args: Any) -> None:
            sys.stderr.write("%s %s\n" % (self.address_string(), fmt % args))

    return Handler


def serve(service: AgentService, port: int = PORT, host: str = "0.0.0.0") -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), make_handler(service))


def main() -> int:
    model = None
    bundle = os.environ.get("AGENT_BUNDLE", "/agent")
    ref = os.environ.get("AGENT_MODEL")
    if ref:
        from agent_providers import resolve  # only needed when a real model is configured

        model = resolve(ref, tier=load_spec(Path(bundle) / "agent.yaml").model.tier, config=os.environ.get("AGENT_PROVIDERS"))
    try:
        ttl = float(os.environ.get("AGENT_APPROVAL_TTL_HOURS", "24"))
    except ValueError:
        ttl = -1.0
    if not ttl > 0:
        print("error: AGENT_APPROVAL_TTL_HOURS must be a positive number of hours", file=sys.stderr)
        return 2
    service = AgentService(bundle, model, os.environ.get("AGENT_TEST_MODE") == "1", os.environ.get("AGENT_TOKEN", ""),
                           approver_token=os.environ.get("AGENT_APPROVER_TOKEN", ""),
                           approvals_dir=os.environ.get("AGENT_APPROVALS_DIR") or None,
                           approval_ttl_hours=ttl)
    port = int(os.environ.get("PORT", PORT))
    card = service.card()
    print(f"serving {card['name']} ({card['bundle_digest'][:19]}) on :{port}, model={card['model']}, test_mode={card['test_mode']}, "
          f"approvals={'on' if card['approvals'] else 'off'}", file=sys.stderr)
    if service.approvals is not None and service.approvals.directory is None:
        print("warning: AGENT_APPROVALS_DIR is not set; approval requests are lost when the agent restarts", file=sys.stderr)
    serve(service, port).serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
