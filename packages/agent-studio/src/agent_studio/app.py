"""The studio's web server: server-rendered pages, no JavaScript (ADR 0019 decision 2).

PR 1 of issue #53: "Use agent". It lists the farm's agents with their last check, and gives each
agent a page to run a task and read the answer with its trace. A held call links to its
approval request.
"""

from __future__ import annotations

import hashlib
import html
import json
import sys
import threading
import urllib.parse
from collections import defaultdict, deque
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from typing import Any, Callable

from .access import HEADER, AccessError, AccessVerifier
from .agents import AgentError, Farm

MAX_FORM = 64_000
MAX_TASK = 8_000
HISTORY = 10  # recent runs kept per user and agent, in memory only

SECURITY_HEADERS = {
    "Content-Security-Policy": "default-src 'none'; style-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}


def esc(value: Any) -> str:
    return html.escape(str(value), quote=True)


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class Studio:
    """State shared by the request handlers: the farm, who may sign in, recent runs, the audit log."""

    def __init__(self, farm: Farm, origin: str, verifier: AccessVerifier | None = None, local_user: str | None = None,
                 log: Callable[[str], None] | None = None, title: str = "Agent studio"):
        if (verifier is None) == (local_user is None):
            raise ValueError("give either an Access verifier or a local user, not both")
        self.farm, self.origin, self.verifier, self.local_user, self.title = farm, origin.rstrip("/"), verifier, local_user, title
        self.log = log or (lambda line: print(line, file=sys.stderr, flush=True))
        self._runs: dict[tuple[str, str], deque] = defaultdict(lambda: deque(maxlen=HISTORY))
        self._lock = threading.Lock()

    def user(self, headers) -> str:
        if self.local_user is not None:
            return self.local_user
        token = headers.get(HEADER, "")
        if not token:
            raise AccessError("no Access token: sign in through Cloudflare Access")
        return self.verifier.verify(token)

    def audit(self, user: str, action: str, **fields: Any) -> None:
        self.log(json.dumps({"at": _now(), "user": user, "action": action, **fields}, ensure_ascii=False, sort_keys=True))

    def remember(self, user: str, agent: str, run: dict[str, Any]) -> None:
        with self._lock:
            self._runs[(user, agent)].appendleft(run)

    def runs(self, user: str, agent: str) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._runs[(user, agent)])


# --- pages -------------------------------------------------------------------------------------


def page(studio: Studio, user: str, title: str, body: str) -> str:
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)} · {esc(studio.title)}</title><link rel="stylesheet" href="/static/studio.css"></head>
<body><header><a class="brand" href="/">{esc(studio.title)}</a>
<nav><a href="/">Use agent</a><span class="soon" title="PR 2 of issue #53">Build</span><span class="soon" title="PR 3 of issue #53">Define</span></nav>
<span class="user">{esc(user)}</span></header>
<main>{body}</main></body></html>"""


def agents_page(studio: Studio, user: str) -> str:
    rows = []
    for a in studio.farm.agents():
        card = a.entry.get("card") or {}
        tools = ", ".join(t["name"] + (" (approval)" if t.get("requires_approval") else "") for t in card.get("tools", []))
        rows.append(f"""<tr><td><a href="/agents/{esc(a.name)}">{esc(a.name)}</a><div class="muted">{esc(card.get('description', ''))}</div></td>
<td><span class="state {esc(a.status)}">{esc(a.status)}</span></td><td>{esc(a.model)}</td><td>{esc(tools)}</td></tr>""")
    table = ("<table><thead><tr><th>Agent</th><th>Last check</th><th>Model</th><th>Tools</th></tr></thead><tbody>"
             + "".join(rows) + "</tbody></table>") if rows else "<p>No agents in this farm yet.</p>"
    return page(studio, user, "Agents", f"<h1>Use an agent</h1>{table}"
                "<p class=\"muted\">The state is the farm's last check: the running agent serves the tested bundle "
                "with the right model and test mode off.</p>")


def _trace(trace: dict[str, Any], agent: str) -> str:
    items = []
    for e in trace.get("events", []):
        a = e.get("attrs", {})
        if e.get("kind") == "tool_call":
            held = a.get("approval_id")
            verdict = ("held for approval" if held else "ran" if a.get("executed") else f"denied: {a.get('reason', '')}")
            link = f' <a href="/agents/{esc(agent)}/approvals/{esc(held)}">{esc(held)}</a>' if held else ""
            items.append(f"<li class=\"call {'held' if held else 'ok' if a.get('executed') else 'denied'}\">"
                         f"<code>{esc(a.get('name'))}</code> <code>{esc(json.dumps(a.get('arguments', {}), ensure_ascii=False))}</code>"
                         f" <span>{esc(verdict)}</span>{link}</li>")
        elif e.get("kind") == "stop":
            items.append(f"<li class=\"stop\">stop: {esc(a.get('reason'))}</li>")
    return "<ol class=\"trace\">" + "".join(items) + "</ol>" if items else ""


def agent_page(studio: Studio, user: str, name: str, error: str = "") -> str | None:
    a = studio.farm.agent(name)
    if a is None:
        return None
    card = a.entry.get("card") or {}
    scope = "".join(f"<li>{esc(s)}</li>" for s in card.get("out_of_scope", []))
    runs = []
    for r in studio.runs(user, name):
        answer = f"<pre class=\"answer\">{esc(r['output'])}</pre>" if r.get("output") is not None else ""
        failed = f"<p class=\"error\">{esc(r['error'])}</p>" if r.get("error") else ""
        runs.append(f"<article class=\"run\"><h3>{esc(r['task'])}</h3><p class=\"muted\">{esc(r['at'])}</p>"
                    f"{failed}{answer}{_trace(r.get('trace') or {}, name)}</article>")
    body = f"""<h1>{esc(a.name)}</h1><p>{esc(card.get('description', ''))}</p>
<p class="muted">Model {esc(a.model)} · last check <span class="state {esc(a.status)}">{esc(a.status)}</span>
· bundle <code>{esc(str(a.entry.get('bundle_digest', ''))[:19])}</code></p>
{f'<details><summary>Out of scope</summary><ul>{scope}</ul></details>' if scope else ''}
{f'<p class="error">{esc(error)}</p>' if error else ''}
<form method="post" action="/agents/{esc(a.name)}/run"><label for="task">Task</label>
<textarea id="task" name="task" rows="4" maxlength="{MAX_TASK}" required></textarea>
<button type="submit">Run</button></form>
<p class="muted">The answer is shown as plain text. Links and images in it are not followed.</p>
{''.join(runs)}"""
    return page(studio, user, a.name, body)


def approval_page(studio: Studio, user: str, name: str, request_id: str) -> str | None:
    a = studio.farm.agent(name)
    if a is None:
        return None
    try:
        req = studio.farm.approval(a, request_id)
    except AgentError as exc:
        return page(studio, user, "Approval request", f"<h1>Approval request</h1><p class=\"error\">{esc(exc)}</p>")
    rows = "".join(f"<tr><th>{esc(k)}</th><td>{esc(v)}</td></tr>" for k, v in (
        ("status", req.get("status")), ("tool", req.get("tool")),
        ("arguments", json.dumps(req.get("arguments", {}), ensure_ascii=False)), ("digest", req.get("digest")),
        ("expires", req.get("expires")), ("decided by", req.get("decided_by") or "-"),
        ("result", req.get("result") or "-"), ("error", req.get("error") or "-")))
    return page(studio, user, "Approval request", f"""<h1>Approval request <code>{esc(request_id)}</code></h1>
<p><a href="/agents/{esc(name)}">Back to {esc(name)}</a></p><table class="kv">{rows}</table>
<p class="muted">An approver decides with <code>agent-factory approvals show</code> and <code>approve</code>
(ADR 0018); approving here comes with PR 2.</p>""")


# --- HTTP --------------------------------------------------------------------------------------


def make_handler(studio: Studio):
    css = resources.files("agent_studio").joinpath("static/studio.css").read_bytes()

    class Handler(BaseHTTPRequestHandler):
        server_version = "agent-studio"
        sys_version = ""

        def _send(self, status: int, body: bytes | str, content_type: str = "text/html; charset=utf-8",
                  extra: dict[str, str] | None = None) -> None:
            data = body.encode() if isinstance(body, str) else body
            self.send_response(status)
            for k, v in {**SECURITY_HEADERS, "Content-Type": content_type, "Content-Length": str(len(data)), **(extra or {})}.items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(data)

        def _user(self) -> str | None:
            try:
                return studio.user(self.headers)
            except AccessError as exc:
                self._send(401, f"<!doctype html><title>Sign in</title><p>{esc(exc)}</p>")
                return None

        def _same_origin(self) -> bool:
            origin = self.headers.get("Origin")
            if origin is None:
                referer = self.headers.get("Referer", "")
                parts = urllib.parse.urlsplit(referer)
                origin = f"{parts.scheme}://{parts.netloc}" if parts.scheme and parts.netloc else ""
            return bool(origin) and origin.rstrip("/") == studio.origin

        def do_GET(self) -> None:  # noqa: N802
            path = urllib.parse.urlsplit(self.path).path
            if path == "/healthz":
                return self._send(200, '{"status": "ok"}', "application/json")
            if path == "/static/studio.css":
                return self._send(200, css, "text/css; charset=utf-8", {"Cache-Control": "max-age=3600"})
            user = self._user()
            if user is None:
                return
            parts = path.strip("/").split("/")
            try:
                if path == "/":
                    return self._send(200, agents_page(studio, user))
                if len(parts) == 2 and parts[0] == "agents":
                    body = agent_page(studio, user, parts[1])
                elif len(parts) == 4 and parts[0] == "agents" and parts[2] == "approvals":
                    body = approval_page(studio, user, parts[1], parts[3])
                else:
                    body = None
            except AgentError as exc:
                return self._send(502, page(studio, user, "Error", f"<p class=\"error\">{esc(exc)}</p>"))
            if body is None:
                return self._send(404, page(studio, user, "Not found", "<h1>Not found</h1>"))
            self._send(200, body)

        def do_POST(self) -> None:  # noqa: N802
            user = self._user()
            if user is None:
                return
            if not self._same_origin():
                return self._send(403, "<!doctype html><p>Refused: the request did not come from the studio's own pages.</p>")
            parts = urllib.parse.urlsplit(self.path).path.strip("/").split("/")
            if not (len(parts) == 3 and parts[0] == "agents" and parts[2] == "run"):
                return self._send(404, page(studio, user, "Not found", "<h1>Not found</h1>"))
            agent = studio.farm.agent(parts[1])
            if agent is None:
                return self._send(404, page(studio, user, "Not found", "<h1>Not found</h1>"))
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = -1
            if not 0 <= length <= MAX_FORM:
                return self._send(413, page(studio, user, "Too large", "<p class=\"error\">The form is too large.</p>"))
            form = urllib.parse.parse_qs(self.rfile.read(length).decode("utf-8", "replace"))
            task = (form.get("task") or [""])[0].strip()
            if not task or len(task) > MAX_TASK:
                return self._send(400, agent_page(studio, user, agent.name, f"Write a task of at most {MAX_TASK} characters."))
            run: dict[str, Any] = {"at": _now(), "task": task}
            try:
                result = studio.farm.run(agent, task)
                run.update(output=result.get("output", ""), trace=result.get("trace") or {})
                held = [e["attrs"]["approval_id"] for e in run["trace"].get("events", [])
                        if e.get("kind") == "tool_call" and e.get("attrs", {}).get("approval_id")]
                studio.audit(user, "run", agent=agent.name, task_sha256=hashlib.sha256(task.encode()).hexdigest(),
                             held=held, stop=next((e["attrs"].get("reason") for e in reversed(run["trace"].get("events", []))
                                                   if e.get("kind") == "stop"), None))
            except AgentError as exc:
                run["error"] = str(exc)
                studio.audit(user, "run", agent=agent.name, task_sha256=hashlib.sha256(task.encode()).hexdigest(), error=str(exc))
            studio.remember(user, agent.name, run)
            self._send(303, "", extra={"Location": f"/agents/{agent.name}"})  # post, redirect, get

        def log_message(self, fmt: str, *args: Any) -> None:  # requests are in the audit log; keep stderr for it
            pass

    return Handler


def serve(studio: Studio, host: str, port: int) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), make_handler(studio))
