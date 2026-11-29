"""The studio's web server: server-rendered pages, no JavaScript (ADR 0019 decision 2).

Three parts, as in issue #53:

- **Use agent**: the farm's agents, a task form, the answer as plain text with its trace, and the
  held calls with their approval requests, which a user with the right may approve or deny.
- **Build**: each configured pipeline's verified ledger, running it, signing the spec and agent
  approvals and the budget confirmation, and the audit package of a done run.
- **Define**: a policy from governance text and an agent from a need, drafted by a model within
  a budget, checked with the same checks as the commands, edited and approved by a person.

Every page and action needs a signed-in user; every action also needs the right for it in
``studio.yaml`` and a request from the studio's own origin.
"""

from __future__ import annotations

import hashlib
import html
import json
import re
import sys
import threading
import urllib.parse
from collections import defaultdict, deque
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from typing import Any, Callable

from .access import HEADER, AccessError, AccessVerifier
from .agents import APPROVAL_ID, AgentError, Farm, decide
from .config import StudioConfig

MAX_FORM = 400_000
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


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class Refused(Exception):
    """An action the user may not take, or that failed; shown to the user, never a stack trace."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


class Studio:
    """State shared by the request handlers."""

    def __init__(self, farm: Farm | None, origin: str, verifier: AccessVerifier | None = None, local_user: str | None = None,
                 log: Callable[[str], None] | None = None, title: str = "Agent studio", config: StudioConfig | None = None,
                 builds=None, workspace=None):
        if (verifier is None) == (local_user is None):
            raise ValueError("give either an Access verifier or a local user, not both")
        self.farm, self.origin, self.verifier, self.local_user, self.title = farm, origin.rstrip("/"), verifier, local_user, title
        self.config = config or StudioConfig()
        self.builds, self.workspace = builds, workspace
        self.log = log or (lambda line: print(line, file=sys.stderr, flush=True))
        self._runs: dict[tuple[str, str], deque] = defaultdict(lambda: deque(maxlen=HISTORY))
        self._flash: dict[str, list[tuple[bool, str]]] = defaultdict(list)
        self._lock = threading.Lock()

    def user(self, headers) -> str:
        if self.local_user is not None:
            return self.local_user.lower()
        token = headers.get(HEADER, "")
        if not token:
            raise AccessError("no Access token: sign in through Cloudflare Access")
        return self.verifier.verify(token)

    def audit(self, user: str, action: str, **fields: Any) -> None:
        self.log(json.dumps({"at": _now(), "user": user, "action": action, **fields}, ensure_ascii=False, sort_keys=True, default=str))

    def remember(self, user: str, agent: str, run: dict[str, Any]) -> None:
        with self._lock:
            self._runs[(user, agent)].appendleft(run)

    def runs(self, user: str, agent: str) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._runs[(user, agent)])

    def flash(self, user: str, ok: bool, text: str) -> None:
        with self._lock:
            self._flash[user].append((ok, text))

    def take_flash(self, user: str) -> list[tuple[bool, str]]:
        with self._lock:
            return self._flash.pop(user, [])

    SECTIONS = {"build": ("build", "approve"), "define": ("define",)}

    def can_see(self, user: str, section: str) -> bool:
        """Use agent is for every signed-in user; Build and Define only for users with a right in them (ADR 0019 decision 9)."""
        return any(self.config.may(user, right) for right in self.SECTIONS.get(section, ())) if section in self.SECTIONS else True

    def require(self, user: str, right: str, what: str) -> None:
        if not self.config.may(user, right):
            raise Refused(f"you may not {what}: studio.yaml does not give {user} the {right!r} right", 403)


# --- page frame --------------------------------------------------------------------------------


def page(studio: Studio, user: str, title: str, body: str, section: str = "use") -> str:
    def link(key: str, href: str, text: str) -> str:
        here = ' class="here"' if key == section else ""
        return f'<a href="{href}"{here}>{text}</a>'

    flashes = "".join(f'<p class="{"ok" if ok else "error"} flash">{esc(t)}</p>' for ok, t in studio.take_flash(user))
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)} · {esc(studio.title)}</title><link rel="stylesheet" href="/static/studio.css"></head>
<body><header><a class="brand" href="/">{esc(studio.title)}</a>
<nav>{link("use", "/", "Use agent")}{link("build", "/build", "Build") if studio.can_see(user, "build") else ""}{link("define", "/define", "Define") if studio.can_see(user, "define") else ""}</nav>
<span class="user">{esc(user)}</span></header>
<main>{flashes}{body}</main></body></html>"""


def _pre(text: str) -> str:
    return f'<pre class="block">{esc(text)}</pre>'


def _form(action: str, fields: str, button: str, cls: str = "") -> str:
    return f'<form method="post" action="{esc(action)}" class="{cls}">{fields}<button type="submit">{esc(button)}</button></form>'


# --- use agent ---------------------------------------------------------------------------------


def agents_page(studio: Studio, user: str) -> str:
    if studio.farm is None:
        return page(studio, user, "Agents", "<h1>Use an agent</h1><p>No farm is configured (start with --farm).</p>")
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
    a = studio.farm.agent(name) if studio.farm else None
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


def _may_decide(studio: Studio, user: str, agent: str) -> bool:
    u = studio.config.user(user)
    return "calls" in u.may and agent in u.calls


def approval_page(studio: Studio, user: str, name: str, request_id: str) -> str | None:
    a = studio.farm.agent(name) if studio.farm else None
    if a is None:
        return None
    try:
        req = studio.farm.approval(a, request_id)
    except AgentError as exc:
        return page(studio, user, "Approval request", f"<h1>Approval request</h1><p class=\"error\">{esc(exc)}</p>")
    rows = "".join(f"<tr><th>{esc(k)}</th><td>{v}</td></tr>" for k, v in (
        ("status", f'<span class="state {esc(req.get("status"))}">{esc(req.get("status"))}</span>'),
        ("tool", f"<code>{esc(req.get('tool'))}</code> {esc(req.get('tool_description') or '')}"),
        ("arguments, exactly as they will be used", _pre(json.dumps(req.get("arguments", {}), indent=2, ensure_ascii=False))),
        ("digest", f"<code>{esc(req.get('digest'))}</code>"), ("task", esc(req.get("task", ""))),
        ("expires", esc(req.get("expires"))), ("decided by", esc(req.get("decided_by") or "-")),
        ("result", esc(req.get("result") or "-")), ("error", esc(req.get("error") or "-"))))
    untrusted = (f'<div class="untrusted"><p><strong>The model\'s own words: untrusted, may be wrong or misleading.</strong> '
                 f'Decide on the arguments above.</p>{_pre(req["model_text"])}</div>') if req.get("model_text") else ""
    actions = ""
    if req.get("status") == "pending":
        if _may_decide(studio, user, name):
            hidden = f'<input type="hidden" name="digest" value="{esc(req.get("digest"))}">'
            note = '<label>Note <input name="note" maxlength="500"></label>'
            actions = ('<div class="actions">'
                       + _form(f"/agents/{name}/approvals/{request_id}", hidden + note + '<input type="hidden" name="decision" value="approve">',
                               "Approve: run this exact call once")
                       + _form(f"/agents/{name}/approvals/{request_id}", note + '<input type="hidden" name="decision" value="deny">',
                               "Deny", "secondary") + "</div>")
        else:
            actions = ('<p class="muted">An approver decides with <code>agent-factory approvals show</code> and <code>approve</code> '
                       "(ADR 0018), or here with the <code>calls</code> right for this agent in studio.yaml.</p>")
    return page(studio, user, "Approval request", f"""<h1>Approval request <code>{esc(request_id)}</code></h1>
<p><a href="/agents/{esc(name)}">Back to {esc(name)}</a></p><table class="kv">{rows}</table>{untrusted}{actions}""")


def post_run(studio: Studio, user: str, name: str, form: dict[str, str]) -> str:
    agent = studio.farm.agent(name) if studio.farm else None
    if agent is None:
        raise Refused("no such agent", 404)
    task = form.get("task", "").strip()
    if not task or len(task) > MAX_TASK:
        raise Refused(f"write a task of at most {MAX_TASK} characters")
    run: dict[str, Any] = {"at": _now(), "task": task}
    try:
        result = studio.farm.run(agent, task)
        run.update(output=result.get("output", ""), trace=result.get("trace") or {})
        events = run["trace"].get("events", [])
        held = [e["attrs"]["approval_id"] for e in events if e.get("kind") == "tool_call" and e.get("attrs", {}).get("approval_id")]
        stop = next((e["attrs"].get("reason") for e in reversed(events) if e.get("kind") == "stop"), None)
        studio.audit(user, "run", agent=agent.name, task_sha256=_sha(task), held=held, stop=stop)
    except AgentError as exc:
        run["error"] = str(exc)
        studio.audit(user, "run", agent=agent.name, task_sha256=_sha(task), error=str(exc))
    studio.remember(user, agent.name, run)
    return f"/agents/{agent.name}"


def post_decision(studio: Studio, user: str, name: str, request_id: str, form: dict[str, str]) -> str:
    agent = studio.farm.agent(name) if studio.farm else None
    if agent is None or not APPROVAL_ID.match(request_id):
        raise Refused("no such approval request", 404)
    if not _may_decide(studio, user, name):
        raise Refused(f"you may not decide {name}'s held calls: studio.yaml gives {user} no 'calls' right for it", 403)
    decision = form.get("decision", "")
    try:
        req = decide(studio.farm, agent, request_id, decision, user, form.get("digest", ""), form.get("note", "")[:500], studio.config)
    except AgentError as exc:
        raise Refused(str(exc)) from exc
    studio.audit(user, f"call-{decision}", agent=name, request=request_id, digest=req.get("digest"), status=req.get("status"))
    studio.flash(user, req.get("status") in ("approved", "denied"), f"{request_id}: {req.get('status')}"
                 + (f", result: {req['result']}" if req.get("result") else "") + (f", error: {req['error']}" if req.get("error") else ""))
    return f"/agents/{name}/approvals/{request_id}"


# --- build -------------------------------------------------------------------------------------


def build_page(studio: Studio, user: str) -> str:
    if not studio.config.pipelines:
        return page(studio, user, "Build", "<h1>Build</h1><p>No pipelines are configured in studio.yaml.</p>", "build")
    rows = []
    for p in studio.config.pipelines:
        s = studio.builds.status(p)
        state = "running" if s["state"].running else (s["ledger"].status if s["ledger"] else ("unverified" if s["error"] else "not run"))
        rows.append(f'<tr><td><a href="/build/{esc(p.name)}">{esc(p.name)}</a></td><td><span class="state {esc(state)}">{esc(state)}</span></td>'
                    f'<td>{esc(s["ledger"].run if s["ledger"] else "")}</td></tr>')
    return page(studio, user, "Build", "<h1>Build</h1><table><thead><tr><th>Pipeline</th><th>Run</th><th>Run id</th></tr></thead>"
                f"<tbody>{''.join(rows)}</tbody></table>", "build")


def pipeline_page(studio: Studio, user: str, name: str) -> str | None:
    p = studio.config.pipeline(name)
    if p is None:
        return None
    s, u = studio.builds.status(p), studio.config.user(user)
    ledger, parts = s["ledger"], [f"<h1>{esc(p.name)}</h1>"]
    if s["state"].running:
        parts.append(f'<p class="muted">Running, started by {esc(s["state"].by)}. Reload to see when it stops.</p>')
    elif s["state"].lines:
        parts.append(f"<h2>Last run from the studio (exit {esc(s['state'].code)})</h2>" + _pre("\n".join(s["state"].lines)))
    if s["error"]:
        parts.append(f'<p class="error">The ledger cannot be trusted: {esc(s["error"])}</p>')
    if s["text"]:
        parts.append("<h2>Ledger</h2>" + _pre(s["text"]))
    if s["pending"]:
        parts.append("<h2>Signed, waiting for the next run</h2><ul>" + "".join(f"<li>{esc(x)}</li>" for x in s["pending"]) + "</ul>")
    actions = []
    if "build" in u.may and not s["state"].running:
        actions.append(_form(f"/build/{p.name}/run", "", "Run the pipeline"))
    if "approve" in u.may and ledger is not None and not s["state"].running:
        minutes = '<label>Hands-on minutes <input name="minutes" type="number" min="0" max="10000"></label>'
        note = '<label>Note <input name="note" maxlength="500"></label>'
        waiting_approval = False
        for which, stage in (("spec", "static"), ("agent", "behaviour")):
            rev = ledger.latest(stage)
            if rev is not None and rev.status == "waiting-approval":
                waiting_approval = True
                actions.append(_form(f"/build/{p.name}/approve", f'<input type="hidden" name="which" value="{which}">{note}{minutes}',
                                     f"Approve the {which} (revision {rev.revision}) as {u.approver}"))
        if (studio.builds.budget(p) is not None and not waiting_approval
                and ledger.status in ("waiting-approval", "budget-exhausted")):
            est = "".join(f"<li>{esc(x)}</li>" for x in studio.builds.estimate(p, ledger))
            actions.append(f"<ul>{est}</ul>" + _form(
                f"/build/{p.name}/confirm-budget",
                f'<label>Hard cap set at the provider, EUR <input name="provider_cap" type="number" step="0.01" min="0.01" required></label>'
                f"{note}{minutes}", "Confirm the pipeline's budget"))
    if "build" in u.may and ledger is not None and ledger.status == "done":
        actions.append(_form(f"/build/{p.name}/package", '<label><input type="checkbox" name="draft" value="1"> '
                             "allow an unapproved risk assessment (draft package)</label>", "Make the audit package"))
    if actions:
        parts.append("<h2>Actions</h2>" + "".join(actions))
    parts.append('<p class="muted">The ledger is checked with the studio\'s pipeline public key, never with ledger.pub from the run '
                 "directory. Approvals here are signed with your key held on the server (ADR 0019 decision 5); the CLI keeps "
                 "it on your own machine. Deployment into the farm stays a command: <code>agent-factory attest --ledger</code>, "
                 "then <code>farm render</code>.</p>")
    summary = studio.builds.last_summary.get(p.name)
    if summary:
        parts.append("<h2>Audit package summary</h2>" + _pre(summary))
    return page(studio, user, p.name, "".join(parts), "build")


def post_build(studio: Studio, user: str, name: str, action: str, form: dict[str, str]) -> str:
    from .build import BuildError

    p = studio.config.pipeline(name)
    if p is None:
        raise Refused("no such pipeline", 404)
    minutes = form.get("minutes", "").strip()
    try:
        minutes_value = int(minutes) if minutes else None
    except ValueError as exc:
        raise Refused("minutes must be a whole number") from exc
    if minutes_value is not None and minutes_value < 0:
        raise Refused("minutes cannot be negative")
    note = form.get("note", "")[:500]
    try:
        if action == "run":
            studio.require(user, "build", "run a pipeline")
            studio.builds.start(p, user)
            studio.flash(user, True, f"{name}: the run started")
        elif action == "approve":
            studio.require(user, "approve", "approve")
            which = form.get("which", "")
            if which not in ("spec", "agent"):
                raise Refused("approve the spec or the agent")
            written = studio.builds.approve(p, user, which, note, minutes_value)
            studio.flash(user, True, f"the {which} approval is signed ({written.name}); the next run records it")
        elif action == "confirm-budget":
            studio.require(user, "approve", "confirm a budget")
            try:
                cap = float(form.get("provider_cap", ""))
            except ValueError as exc:
                raise Refused("the provider cap is a number of EUR") from exc
            written = studio.builds.confirm_budget(p, user, cap, note, minutes_value)
            studio.flash(user, True, f"the budget confirmation is signed ({written.name}); the next run records it")
        elif action == "package":
            studio.require(user, "build", "make an audit package")
            out, summary = studio.builds.package(p, user, draft=form.get("draft") == "1")
            studio.builds.last_summary[name] = summary
            studio.flash(user, True, f"the audit package is written to {out}")
        else:
            raise Refused("no such action", 404)
    except BuildError as exc:
        studio.audit(user, f"build-{action}", pipeline=name, refused=str(exc))
        raise Refused(str(exc)) from exc
    studio.audit(user, f"build-{action}", pipeline=name)
    return f"/build/{name}"


# --- define ------------------------------------------------------------------------------------


def define_page(studio: Studio, user: str) -> str:
    ws = studio.workspace
    if ws is None:
        return page(studio, user, "Define", "<h1>Define</h1><p>No workspace is configured (studio.yaml, define:).</p>", "define")
    d = studio.config.define

    def listing(kind: str) -> str:
        items = []
        for n in ws.names(kind):
            state = "approved" if ws.approved(kind, n) else "draft"
            items.append(f'<li><a href="/define/{kind}/{esc(n)}">{esc(n)}</a> <span class="state {state}">{state}</span></li>')
        return "<ul>" + "".join(items) + "</ul>" if items else "<p class=\"muted\">None yet.</p>"

    policies = [n for n in ws.names("policy") if ws.approved("policy", n)]
    options = '<option value="">(none)</option>' + "".join(f'<option value="{esc(n)}">{esc(n)}</option>' for n in policies)
    can = studio.config.may(user, "define")
    budget = (f'<p class="muted">Drafts use <code>{esc(d.model)}</code>, at most {d.budget_eur:.2f} EUR each, bounded before the '
              "call. A draft is a proposal: it is checked here, and a person approves it.</p>")
    forms = ""
    if can:
        docs = "".join(f'<label>Document {i} title <input name="title{i}" maxlength="100"></label>'
                       f'<textarea name="doc{i}" rows="{6 if i == 1 else 3}"{" required" if i == 1 else ""}></textarea>' for i in (1, 2, 3))
        forms = ("<h2>Draft a policy from governance documents</h2>"
                 + _form("/define/policy/draft", '<label>Name <input name="name" pattern="[a-z0-9][a-z0-9-]*" required></label>' + docs,
                         "Draft the policy")
                 + "<h2>Draft an agent from a need</h2>"
                 + _form("/define/agent/draft", '<label>Name <input name="name" pattern="[a-z0-9][a-z0-9-]*" required></label>'
                         '<label>Need</label><textarea name="need" rows="6" required></textarea>'
                         f'<label>Policy (approved) <select name="policy">{options}</select></label>', "Draft the agent"))
    return page(studio, user, "Define", f"<h1>Define</h1>{budget}<h2>Policies</h2>{listing('policy')}"
                f"<h2>Agents</h2>{listing('agent')}{forms}", "define")


def item_page(studio: Studio, user: str, kind: str, name: str) -> str | None:
    from .define import EDITABLE, DefineError

    ws = studio.workspace
    try:
        if ws is None or not ws.folder(kind, name).is_dir():
            return None
    except DefineError:
        return None
    can = studio.config.may(user, "define")
    draft = ws.meta(kind, name, "draft.json") or {}
    approval = ws.approved(kind, name)
    cost = draft.get("cost") or {}
    parts = [f"<h1>{esc(kind)}: {esc(name)}</h1>",
             f'<p class="muted">Drafted by {esc(draft.get("by", "?"))} at {esc(draft.get("at", "?"))} with {esc(cost.get("model", "?"))}: '
             f'{esc(cost.get("input_tokens", "?"))} input + {esc(cost.get("output_tokens", "?"))} output tokens, '
             f'{esc(cost.get("eur", "?"))} EUR (bound {esc(cost.get("upper_bound_eur", "?"))}, budget {esc(cost.get("budget_eur", "?"))}).</p>',
             (f'<p class="ok">Approved by {esc(approval["by"])} at {esc(approval["at"])}.</p>' if approval
              else '<p class="muted">Not approved: a draft is a proposal until a person approves it.</p>')]
    checks = ws.checks(kind, name)
    parts.append("<h2>Checks</h2><ul class=\"checks\">" + "".join(
        f'<li class="{"ok" if ok else "error"}"><strong>{esc(c)}</strong>: {"passed" if ok else "failed"}'
        + "".join(f"<div>{esc(line)}</div>" for line in lines) + "</li>" for c, ok, lines in checks) + "</ul>")
    for file in EDITABLE[kind]:
        text = ws.read(kind, name, file) or ""
        if can:
            parts.append(f"<h2>{esc(file)}</h2>" + _form(f"/define/{kind}/{name}/save",
                                                       f'<input type="hidden" name="file" value="{esc(file)}">'
                                                       f'<textarea name="text" rows="18" class="code">{esc(text)}</textarea>', f"Save {file}"))
        else:
            parts.append(f"<h2>{esc(file)}</h2>" + _pre(text))
    notes = ws.read(kind, name, "report.md" if kind == "policy" else "design-notes.md")
    if notes:
        parts.append(f"<h2>{'Report' if kind == 'policy' else 'Design notes'} (the model's, untrusted)</h2>" + _pre(notes))
    if can and not approval:
        parts.append("<h2>Approve</h2>" + _form(f"/define/{kind}/{name}/approve", '<label>Note <input name="note" maxlength="500"></label>',
                                                f"Approve this {kind} as {user}"))
    return page(studio, user, name, "".join(parts), "define")


def post_define(studio: Studio, user: str, kind: str, name: str | None, action: str, form: dict[str, str]) -> str:
    from .define import DefineError

    studio.require(user, "define", "define policies or agents")
    ws = studio.workspace
    if ws is None:
        raise Refused("no workspace is configured")
    try:
        if action == "draft":
            name = form.get("name", "").strip()
            if kind == "policy":
                docs = {form.get(f"title{i}", "").strip() or f"document {i}": form.get(f"doc{i}", "") for i in (1, 2, 3)}
                d = ws.draft_policy(name, docs, user)
            else:
                d = ws.draft_agent(name, form.get("need", ""), form.get("policy") or None, user)
            studio.audit(user, f"define-{kind}-draft", name=name, cost=d.cost)
            studio.flash(user, True, f"drafted {kind} {name}: {d.cost['eur']} EUR; check it and approve it")
        elif action == "save":
            ws.save(kind, name, form.get("file", ""), form.get("text", ""))
            studio.audit(user, f"define-{kind}-save", name=name, file=form.get("file"), sha256=_sha(form.get("text", "")))
            studio.flash(user, True, f"saved {form.get('file')}; it needs approval again")
        elif action == "approve":
            record = ws.approve(kind, name, user, form.get("note", "")[:500])
            studio.audit(user, f"define-{kind}-approve", name=name, sha256=record["sha256"])
            studio.flash(user, True, f"approved {kind} {name}")
        else:
            raise Refused("no such action", 404)
    except DefineError as exc:
        studio.audit(user, f"define-{kind}-{action}", name=name, refused=str(exc))
        raise Refused(str(exc)) from exc
    return f"/define/{kind}/{name}"


# --- HTTP --------------------------------------------------------------------------------------

AGENT = r"([a-z0-9][a-z0-9-]*)"


def make_handler(studio: Studio):
    css = resources.files("agent_studio").joinpath("static/studio.css").read_bytes()
    gets: list[tuple[re.Pattern, Callable[..., str | None]]] = [
        (re.compile(r"^/$"), lambda u: agents_page(studio, u)),
        (re.compile(rf"^/agents/{AGENT}$"), lambda u, n: agent_page(studio, u, n)),
        (re.compile(rf"^/agents/{AGENT}/approvals/([^/]+)$"), lambda u, n, r: approval_page(studio, u, n, r)),
        (re.compile(r"^/build$"), lambda u: build_page(studio, u)),
        (re.compile(rf"^/build/{AGENT}$"), lambda u, n: pipeline_page(studio, u, n)),
        (re.compile(r"^/define$"), lambda u: define_page(studio, u)),
        (re.compile(rf"^/define/(policy|agent)/{AGENT}$"), lambda u, k, n: item_page(studio, u, k, n)),
    ]
    posts: list[tuple[re.Pattern, Callable[..., str]]] = [
        (re.compile(rf"^/agents/{AGENT}/run$"), lambda u, f, n: post_run(studio, u, n, f)),
        (re.compile(rf"^/agents/{AGENT}/approvals/([^/]+)$"), lambda u, f, n, r: post_decision(studio, u, n, r, f)),
        (re.compile(rf"^/build/{AGENT}/(run|approve|confirm-budget|package)$"), lambda u, f, n, a: post_build(studio, u, n, a, f)),
        (re.compile(r"^/define/(policy|agent)/draft$"), lambda u, f, k: post_define(studio, u, k, None, "draft", f)),
        (re.compile(rf"^/define/(policy|agent)/{AGENT}/(save|approve)$"), lambda u, f, k, n, a: post_define(studio, u, k, n, a, f)),
    ]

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

        def _error(self, user: str, status: int, message: str) -> None:
            self._send(status, page(studio, user, "Refused", f'<h1>Refused</h1><p class="error">{esc(message)}</p>'
                                    '<p>Go back to correct it, or <a href="/">start over</a>.</p>'))

        def do_GET(self) -> None:  # noqa: N802
            path = urllib.parse.urlsplit(self.path).path
            if path == "/healthz":
                return self._send(200, '{"status": "ok"}', "application/json")
            if path == "/static/studio.css":
                return self._send(200, css, "text/css; charset=utf-8", {"Cache-Control": "max-age=3600"})
            user = self._user()
            if user is None:
                return
            section = path.strip("/").split("/")[0]
            if section in studio.SECTIONS and not studio.can_see(user, section):
                return self._error(user, 403, f"{section.capitalize()} is for users with a right in it in studio.yaml; "
                                              f"{user} may only use agents")
            try:
                for pattern, handler in gets:
                    m = pattern.match(path)
                    if m:
                        body = handler(user, *m.groups())
                        break
                else:
                    body = None
            except AgentError as exc:
                return self._error(user, 502, str(exc))
            if body is None:
                return self._send(404, page(studio, user, "Not found", "<h1>Not found</h1>"))
            self._send(200, body)

        def do_POST(self) -> None:  # noqa: N802
            user = self._user()
            if user is None:
                return
            if not self._same_origin():
                return self._send(403, "<!doctype html><p>Refused: the request did not come from the studio's own pages.</p>")
            path = urllib.parse.urlsplit(self.path).path
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = -1
            if not 0 <= length <= MAX_FORM:
                return self._error(user, 413, "the form is too large")
            raw = urllib.parse.parse_qs(self.rfile.read(length).decode("utf-8", "replace"), keep_blank_values=True)
            form = {k: v[0] for k, v in raw.items()}
            for pattern, handler in posts:
                m = pattern.match(path)
                if m:
                    try:
                        target = handler(user, form, *m.groups())
                    except Refused as exc:
                        return self._error(user, exc.status, str(exc))
                    return self._send(303, "", extra={"Location": target})  # post, redirect, get
            self._send(404, page(studio, user, "Not found", "<h1>Not found</h1>"))

        def log_message(self, fmt: str, *args: Any) -> None:  # requests are in the audit log; keep stderr for it
            pass

    return Handler


def serve(studio: Studio, host: str, port: int) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), make_handler(studio))
