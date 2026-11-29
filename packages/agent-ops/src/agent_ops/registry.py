"""Registry of deployed agents, and a static portal page generated from it.

The registry records what is running, not what is planned: an entry comes from a
deployment record (deployment.json), and can be checked against the live agent
with the same smoke test that verifies a deployment. The portal shows, for each
agent, what it does, what it may use, how it was tested and whether the running
agent was last found to match.
"""

from __future__ import annotations

import html
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from agent_spec import REGISTRY_ENTRY_FORMAT

from agent_factory import LOCAL_TARGETS as LOCAL, FactoryError, smoke

ENTRY_FORMAT = REGISTRY_ENTRY_FORMAT
NAME = re.compile(r"^[a-z0-9][a-z0-9-]*$")


def _file(registry: str | Path, name: str, target: str) -> Path:
    """One entry per agent and target: the same agent may run in several places."""
    return Path(registry) / "agents" / f"{name}@{target}.json"


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def add(deployment_path: str | Path, registry: str | Path, url: str | None = None, token: str = "", check: bool = True) -> dict[str, Any]:
    path = Path(deployment_path)
    path = path / "deployment.json" if path.is_dir() else path
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise FactoryError(f"cannot read the deployment: {exc}") from exc
    if not NAME.match(str(d.get("name", ""))):
        raise FactoryError(f"deployment has an invalid agent name: {d.get('name')!r}")
    if not NAME.match(str(d.get("target", ""))):
        raise FactoryError(f"deployment has an invalid target: {d.get('target')!r}")
    if url is None and d.get("target") in LOCAL:
        host = "127.0.0.1" if d["bind"] in ("0.0.0.0", "::") else d["bind"]
        url = f"http://{host}:{d['port']}"
    entry: dict[str, Any] = {
        "format": ENTRY_FORMAT,
        "name": d["name"], "version": d["version"], "target": d["target"],
        "url": d.get("platform", {}).get("public_url") or url,  # where callers reach it; the check may use another address
        "image": d["image"], "model": d["model"], "bundle_digest": d["bundle_digest"],
        "spec_sha256": d["spec_sha256"], "policy": d.get("policy"),
        "require_token": d.get("require_token", True), "card": d.get("card", {}),
        "attestation": d.get("attestation"), "registered": _now(),
        "status": {"state": "unverified", "checked": None, "problems": []},
    }
    if url and check:
        problems = smoke(url, d, token)
        entry["status"] = {"state": "verified" if not problems else "failed", "checked": _now(), "problems": problems}
    out = _file(registry, d["name"], d["target"])
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(entry, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return entry


def entries(registry: str | Path) -> list[dict[str, Any]]:
    directory = Path(registry) / "agents"
    found = []
    for file in sorted(directory.glob("*.json")) if directory.is_dir() else []:
        try:
            data = json.loads(file.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise FactoryError(f"{file}: not valid JSON: {exc}") from exc
        if data.get("format") != ENTRY_FORMAT:
            raise FactoryError(f"{file}: not a registry entry")
        found.append(data)
    return found


def remove(name: str, registry: str | Path, target: str | None = None) -> list[str]:
    """Remove an agent's entries, from one target or all. Returns the targets removed."""
    if not NAME.match(name) or (target is not None and not NAME.match(target)):
        raise FactoryError(f"invalid agent name or target: {name!r}, {target!r}")
    removed = []
    for e in entries(registry):
        if e["name"] == name and (target is None or e["target"] == target):
            _file(registry, name, e["target"]).unlink()
            removed.append(e["target"])
    return removed


STYLE = """
:root{--bg:#f6f7f9;--card:#fff;--text:#1d2329;--muted:#5b6670;--line:#dde2e7;--ok:#1b7f45;--bad:#b42318;--warn:#8a5a00}
@media (prefers-color-scheme:dark){:root{--bg:#14181c;--card:#1d2329;--text:#e7ebee;--muted:#9aa5ae;--line:#2e363d;--ok:#4cc38a;--bad:#ff8a80;--warn:#f0c060}}
*{box-sizing:border-box}body{margin:0;font:15px/1.5 system-ui,sans-serif;background:var(--bg);color:var(--text)}
main{max-width:1100px;margin:0 auto;padding:24px 16px}h1{font-size:22px;margin:0 0 4px}p.sub{color:var(--muted);margin:0 0 20px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(320px,1fr));gap:16px}
article{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:16px}
h2{font-size:17px;margin:0}.meta{color:var(--muted);font-size:13px;margin:2px 0 10px}
.state{display:inline-block;font-size:12px;font-weight:600;padding:1px 8px;border-radius:10px;border:1px solid currentColor}
.verified{color:var(--ok)}.failed{color:var(--bad)}.unverified{color:var(--warn)}
dl{display:grid;grid-template-columns:max-content 1fr;gap:2px 10px;margin:10px 0;font-size:13px}dt{color:var(--muted)}dd{margin:0;overflow-wrap:anywhere}
ul{margin:4px 0 0;padding-left:18px;font-size:13px}code{font-size:12px}
"""


def _list(items: list[str]) -> str:
    return "<ul>" + "".join(f"<li>{item}</li>" for item in items) + "</ul>" if items else "<span>none</span>"


def _card(e: dict[str, Any]) -> str:
    esc = html.escape
    card, status = e.get("card", {}), e.get("status", {})
    gate = card.get("gate", {})
    tools = [f"<code>{esc(t['name'])}</code>" + (" (needs approval)" if t.get("requires_approval") else "") for t in card.get("tools", [])]
    domains = [f"{esc(str(name))} {esc(str(v.get('passed')))}/{esc(str(v.get('runs')))}" for name, v in gate.get("domains", {}).items()]
    problems = [esc(p) for p in status.get("problems", [])]
    signed = e.get("attestation")
    rows = [
        ("Owner", esc(card.get("owner", ""))),
        ("Runs on", esc(e["target"]) + (f" · <code>{esc(e['url'])}</code>" if e.get("url") else "")),
        ("Model", f"<code>{esc(e['model'])}</code>"),
        ("Tools", _list(tools)),
        ("Will not", _list([esc(x) for x in card.get("out_of_scope", [])])),
        ("Budgets", ", ".join(f"{esc(str(k))} {esc(str(v))}" for k, v in card.get("budgets", {}).items())),
        ("Policy", esc(e.get("policy") or "none")),
        ("Gate", ", ".join(domains) or "unknown"),
        ("Behaviour", "tested on a real model" if gate.get("behaviour_tested") else "not tested on a real model"),
        ("Manual controls", _list([f"<code>{esc(m)}</code>" for m in gate.get("manual_controls", [])])),
        ("Bundle", f"<code>{esc(e['bundle_digest'][:19])}…</code>"),
        ("Signed", f"key <code>{esc(signed['keyid'])}</code>" if signed else "no"),
    ]
    if problems:
        rows.append(("Problems", _list(problems)))
    checked = f" · checked {esc(status['checked'])}" if status.get("checked") else ""
    state = esc(status.get("state", "unverified"))
    return (f'<article><h2>{esc(e["name"])} <span class="state {state}">{state}</span></h2>'
            f'<div class="meta">{esc(e["target"])} · version {esc(e["version"])}{checked}</div><p>{esc(card.get("description", ""))}</p>'
            "<dl>" + "".join(f"<dt>{k}</dt><dd>{v}</dd>" for k, v in rows) + "</dl></article>")


def portal(registry: str | Path, title: str = "Agents", *, nav: bool = False) -> str:
    """The agent view. With ``nav`` it is a page of the combined portal (skills first), in its visual language."""
    found = entries(registry)
    verified = sum(e.get("status", {}).get("state") == "verified" for e in found)
    cards = "".join(_card(e) for e in found) or "<p>No agents registered.</p>"
    if nav:
        from .skills_portal import shell

        body = (f'<main><div class="wrap sect"><h2 class="t">{html.escape(title)}</h2><p class="sub">{len(found)} agent(s), {verified} verified against '
                f'the running service. Generated {_now()} from the agent registry.</p><div class="agents">{cards}</div></div></main>')
        return shell(title, body, "agents")
    return ("<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
            f"<title>{html.escape(title)}</title><style>{STYLE}</style></head><body><main>"
            f"<h1>{html.escape(title)}</h1><p class=\"sub\">{len(found)} agent(s), {verified} verified against the running service. "
            f"Generated {_now()} from the agent registry.</p><div class=\"grid\">{cards}</div></main></body></html>\n")
