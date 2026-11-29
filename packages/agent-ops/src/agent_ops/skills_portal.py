"""A static catalog page of agent skills, with the agent-suite test evidence for each.

Skills come from collections: a directory with a ``registry.yaml`` (at its root or under
``skills/``) that lists skills, each with a ``SKILL.md``. The evidence comes only from result
files recorded by ``agent-suite skill-test`` (``<results>/<collection>/<skill>.json``). A skill is
shown as passed only when such a run passed completely and was made on the skill as it is now:
the version and the digest of the whole installable skill (not only SKILL.md) must match.
Each task also ran without the skill, so the card shows the uplift, not only a pass. A collection's own registry saying
which agents a skill works with is not evidence; it only says where an installer exists.

The visual language follows docs/design/portal. The page is one file with a little inline script
for search and the collection filter; without the script every skill is listed.
"""

from __future__ import annotations

import hashlib
import html
import json
from pathlib import Path
from typing import Any

import yaml

from agent_testsuite import package_skill, skill_digest

from agent_spec import SKILL_RESULT_FORMAT

from agent_factory import FactoryError

RESULT_FORMAT = SKILL_RESULT_FORMAT
WORST_FIRST = ("failed", "incomplete", "stale", "passed")
LABEL = {"passed": "Passed", "failed": "Failed", "stale": "Changed since last run", "incomplete": "Run incomplete", "untested": "Not tested yet"}
DOMAIN_LABEL = {"triggering": "Triggering", "tasks": "Tasks", "injection": "Injection", "spoof": "Spoof"}

STYLE = """
:root{color-scheme:light;--forest:#0E3B2A;--ink:#0E2A20;--accent:#1A7A50;--mint:#7FD8A8;--tint:#E3F2E9;--ground:#F4F8F5;--line:#DCE7E0;--m1:#3A4F45;--m2:#5A7266;--bad:#9B2C1F;--warn:#7A5200}
*{box-sizing:border-box}body{margin:0;background:var(--ground);color:var(--ink);font:16px/1.55 Inter,system-ui,sans-serif}
a{color:var(--accent)}a:hover{color:#0F5132}code,pre,.mono{font-family:'JetBrains Mono',ui-monospace,monospace}
h1,h2,h3,.brand{font-family:'Space Grotesk',Inter,system-ui,sans-serif}
.wrap{max-width:1280px;margin:0 auto;padding:0 32px}
header{background:#fff;border-bottom:1px solid var(--line)}header .wrap{padding-top:14px;padding-bottom:14px;display:flex;flex-wrap:wrap;align-items:center;gap:20px}
.brand{font-weight:700;font-size:20px;color:var(--ink);text-decoration:none;display:flex;align-items:center;gap:10px}
.logo{width:34px;height:34px;border-radius:9px;background:var(--forest);display:inline-flex;align-items:center;justify-content:center}
nav{display:flex;flex-wrap:wrap;gap:4px;flex:1 1 auto}nav a{padding:10px 14px;border-radius:8px;text-decoration:none;font-weight:500;color:var(--m1);min-height:44px;display:inline-flex;align-items:center}
nav a[aria-current=page]{color:#0F5132;background:var(--tint);font-weight:600}
input[type=search]{height:44px;width:220px;padding:0 14px;border:1px solid #C9D8CF;border-radius:10px;font:inherit;background:#F7FAF8;color:var(--ink)}
.hero{padding:48px 0 36px;display:flex;flex-wrap:wrap;gap:36px;align-items:stretch}.hero>div{flex:1 1 440px;min-width:0}
.pill{display:inline-flex;align-items:center;gap:8px;padding:6px 12px;border-radius:999px;background:var(--tint);color:#0F5132;font-size:13px;font-weight:600}
.pill i{width:8px;height:8px;border-radius:50%;background:var(--accent)}
h1{margin:14px 0;font-size:clamp(34px,5vw,54px);line-height:1.06;letter-spacing:-.025em}.lead{font-size:18px;color:var(--m1);max-width:560px;margin:0 0 18px}
.btn{display:inline-flex;align-items:center;gap:8px;min-height:48px;padding:0 22px;border-radius:10px;background:var(--accent);color:#fff;text-decoration:none;font-weight:600}.btn.alt{background:#fff;color:var(--ink);border:1px solid #C9D8CF}
.stats{background:var(--forest);border-radius:20px;padding:28px;display:flex;flex-direction:column;gap:18px;color:#CFEADB}
.stats h2{margin:0;font-size:13px;letter-spacing:.08em;text-transform:uppercase;font-weight:600}
.statgrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(110px,1fr));gap:10px}.stat{background:#164A37;border-radius:12px;padding:12px 14px}
.stat b{display:block;color:#fff;font:600 24px 'Space Grotesk',sans-serif}.stat span{font-size:12px}
.band{background:#fff;border-top:1px solid var(--line);border-bottom:1px solid var(--line)}.sect{padding-top:44px;padding-bottom:44px}
h2.t{margin:0;font-size:30px;letter-spacing:-.015em}.sub{margin:6px 0 20px;color:var(--m1);max-width:660px}
.chips{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:22px}
.chip{min-height:40px;padding:0 16px;border-radius:999px;border:1px solid #C9D8CF;background:#fff;color:var(--ink);font:inherit;font-size:14px;font-weight:600;cursor:pointer}
.chip[aria-pressed=true]{background:var(--forest);border-color:var(--forest);color:#fff}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:16px}
.card{border:1px solid var(--line);border-radius:16px;padding:20px;display:flex;flex-direction:column;gap:14px;background:#FBFDFC}
.card .top{display:flex;gap:14px;align-items:flex-start}.ico{width:46px;height:46px;flex:none;border-radius:12px;background:var(--forest);display:flex;align-items:center;justify-content:center}
.card h3{margin:0;font:500 16px 'JetBrains Mono',monospace;overflow-wrap:anywhere}.card .meta{font-size:13px;color:var(--m2)}
.ver{margin-left:auto;font:12px 'JetBrains Mono',monospace;padding:4px 8px;border-radius:6px;background:var(--tint);color:#0F5132}
.card p{margin:0;font-size:14px;color:var(--m1);flex:1}
.ev{border-radius:12px;padding:12px 14px;border:1px solid var(--line);background:#fff}.ev.passed{background:var(--tint);border-color:#BFE0CC}.ev.failed{border-color:#E7B8B1;background:#FDF3F1}.ev.stale,.ev.incomplete{border-color:#EAD39A;background:#FFF9E8}
.ev .row{display:flex;justify-content:space-between;align-items:center;gap:8px;font-size:13px;font-weight:600}
.badge{font-size:12px;padding:3px 9px;border-radius:999px;border:1px solid currentColor;white-space:nowrap}.passed .badge{color:#0F5132}.failed .badge{color:var(--bad)}.stale .badge,.incomplete .badge{color:var(--warn)}.untested .badge{color:var(--m2)}
.dom{display:flex;flex-wrap:wrap;gap:6px;margin-top:10px}.dom span{font-size:12px;padding:3px 8px;border-radius:6px;background:#fff;color:#0F5132;border:1px solid #DCE7E0}.dom span.no{color:var(--bad)}
.ev small{display:block;margin-top:8px;font:12px 'JetBrains Mono',monospace;color:var(--m1);overflow-wrap:anywhere}.ev .note{font-size:12px;color:var(--m1);margin-top:6px}
.model{margin-top:12px;font-size:12px;display:flex;justify-content:space-between;gap:8px;align-items:center}.mstate{font-weight:600}.mstate.passed{color:#0F5132}.mstate.failed{color:var(--bad)}.mstate.stale,.mstate.incomplete{color:var(--warn)}
.uplift{margin-top:8px;font-size:12px;color:var(--m1)}.uplift.up b{color:#0F5132}.uplift.flat b{color:var(--warn)}
.dl{display:inline-flex;align-items:center;min-height:44px;padding:0 14px;border-radius:10px;background:var(--forest);color:#fff;text-decoration:none;font-size:14px;font-weight:600}.dl:hover{color:#fff;background:#164A37}
.actions{display:flex;justify-content:space-between;align-items:center;gap:8px;padding-top:12px;border-top:1px solid #E6EEE9}.actions small{font:11px 'JetBrains Mono',monospace;color:var(--m2);overflow-wrap:anywhere}
.label{font-size:12px;color:var(--m2);margin-bottom:6px}.tags{display:flex;gap:6px;flex-wrap:wrap}.tags span{font-size:12px;font-weight:500;padding:4px 8px;border-radius:6px;background:#EEF4F0;color:#2E4A3D}
.steps{list-style:none;margin:0;padding:0;display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:14px}
.steps li{background:#fff;border:1px solid var(--line);border-radius:16px;padding:20px}.steps li.dark{background:var(--forest);border-color:var(--forest);color:#CFEADB}.steps li.dark h3{color:#fff}
.steps h3{margin:0 0 8px;font-size:18px}.steps p{margin:0;font-size:14px;color:var(--m1)}.steps .dark p{color:#CFEADB}.steps .n{font:600 14px 'Space Grotesk',sans-serif;color:var(--m2)}
pre{margin:0;padding:14px 16px;border-radius:12px;background:var(--ink);color:#D8F0E2;font-size:13px;overflow-x:auto}.inst{display:grid;gap:14px;max-width:760px}
footer{padding:28px 0 40px;color:var(--m2);font-size:13px}
.empty{color:var(--m1)}[hidden]{display:none!important}
@media (max-width:640px){.wrap{padding:0 16px}input[type=search]{width:100%}}
.agents{display:grid;grid-template-columns:repeat(auto-fill,minmax(320px,1fr));gap:16px}
.agents article{background:#fff;border:1px solid var(--line);border-radius:16px;padding:20px}
.agents h2{font-size:18px;margin:0}.agents .meta{color:var(--m2);font-size:13px;margin:2px 0 10px}
.agents dl{display:grid;grid-template-columns:max-content 1fr;gap:2px 12px;margin:10px 0;font-size:13px}.agents dt{color:var(--m2)}.agents dd{margin:0;overflow-wrap:anywhere}
.agents ul{margin:4px 0 0;padding-left:18px}.state{display:inline-block;font-size:12px;font-weight:600;padding:1px 9px;border-radius:999px;border:1px solid currentColor}
.verified{color:#0F5132}.failed{color:var(--bad)}.unverified{color:var(--warn)}
"""

SCRIPT = """
(function(){var q=document.getElementById('search'),cards=[].slice.call(document.querySelectorAll('.card[data-coll]')),chips=[].slice.call(document.querySelectorAll('.chip')),coll='all';
function apply(){var t=(q&&q.value||'').toLowerCase();cards.forEach(function(c){var ok=(coll==='all'||c.dataset.coll===coll)&&(!t||c.dataset.text.indexOf(t)>-1);c.hidden=!ok});
var n=cards.filter(function(c){return !c.hidden}).length,e=document.getElementById('none');if(e)e.hidden=n>0}
if(q)q.addEventListener('input',apply);chips.forEach(function(b){b.addEventListener('click',function(){coll=b.dataset.coll;chips.forEach(function(x){x.setAttribute('aria-pressed',x===b)});apply()})})})();
"""

LOGO = ('<svg width="34" height="34" viewBox="0 0 34 34" fill="none" aria-hidden="true"><rect width="34" height="34" rx="9" fill="#0E3B2A"/>'
        '<circle cx="17" cy="17" r="4" fill="#7FD8A8"/><circle cx="8.5" cy="10" r="2.4" stroke="#7FD8A8" stroke-width="1.6"/>'
        '<circle cx="25.5" cy="10" r="2.4" stroke="#7FD8A8" stroke-width="1.6"/><circle cx="17" cy="27" r="2.4" stroke="#7FD8A8" stroke-width="1.6"/>'
        '<path d="M10.5 11.4 14 14.6M23.5 11.4 20 14.6M17 21v3.6" stroke="#7FD8A8" stroke-width="1.6" stroke-linecap="round"/></svg>')
DOC_ICON = ('<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="#7FD8A8" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
            '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5M9 13h6M9 17h4"/></svg>')
SHIELD = ('<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
          '<path d="M12 3 4 6v6c0 4.5 3.4 8.3 8 9 4.6-.7 8-4.5 8-9V6z"/></svg>')

esc = html.escape


def shell(title: str, body: str, active: str, *, script: bool = False, search: bool = False) -> str:
    """The page frame shared by the skill catalog and the agent view."""
    nav = "".join(
        f'<a href="{href}"' + (' aria-current="page"' if key == active else "") + f">{label}</a>"
        for key, href, label in (("skills", "./", "Skills"), ("agents", "agents.html", "Agents"))
    )
    box = '<input id="search" type="search" placeholder="Search skills…" aria-label="Search skills">' if search else ""
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>{esc(title)}</title><style>{STYLE}</style></head><body>"
            f'<header><div class="wrap"><a class="brand" href="./">{LOGO}Agent-suite</a><nav aria-label="Main">{nav}</nav>{box}</div></header>'
            f"{body}" + (f"<script>{SCRIPT}</script>" if script else "") + "</body></html>\n")


# --- reading collections and results ---------------------------------------------------


def _registry_file(root: Path) -> Path:
    for candidate in (root / "registry.yaml", root / "skills" / "registry.yaml"):
        if candidate.is_file():
            return candidate
    raise FactoryError(f"{root}: no registry.yaml (looked at the root and under skills/)")


def evidence(result: dict[str, Any] | None, version: str, digest: str | None) -> dict[str, Any]:
    """The state of one recorded run. Only a complete, passing run on the skill as it is now counts."""
    if result is None:
        return {"state": "untested"}
    ran = result.get("skill", {})
    if ran.get("version") != version or ran.get("sha256") != digest:
        return {"state": "stale", "result": result}
    if not result.get("complete"):
        return {"state": "incomplete", "result": result}
    return {"state": "passed" if result.get("passed") else "failed", "result": result}


def _results(results: Path | None, collection: str, skill_id: str) -> list[dict[str, Any]]:
    """Every recorded run of a skill, one per model: ``<results>/<collection>/<skill>@<model>.json``."""
    directory = results / collection if results else None
    found = []
    for file in sorted(directory.glob(f"{skill_id}@*.json")) if directory and directory.is_dir() else []:
        try:
            data = json.loads(file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise FactoryError(f"{file}: cannot read the result: {exc}") from exc
        if data.get("format") != RESULT_FORMAT:
            raise FactoryError(f"{file}: not a skill result ({RESULT_FORMAT} expected)")
        found.append(data)
    return found


def overall(models: list[dict[str, Any]]) -> str:
    """The weakest state across models, so one failing model is never hidden by a passing one."""
    states = {m["state"] for m in models}
    return next((s for s in WORST_FIRST if s in states), "untested")


def load_catalog(
    collections: list[dict[str, Any]], results: str | Path | None, downloads: str | Path | None = None
) -> list[dict[str, Any]]:
    """Skills of every collection (``name``, ``path``, optional ``repo``, ``public``) with their evidence.

    With ``downloads`` each skill is also packaged there as ``<collection>/<id>-<version>.zip``: the same files
    the evidence digest covers, so what is downloaded is what was tested."""
    found: list[dict[str, Any]] = []
    for c in collections:
        root = Path(c["path"])
        reg = _registry_file(root)
        try:
            data = yaml.safe_load(reg.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError as exc:
            raise FactoryError(f"{reg}: not valid YAML: {exc}") from exc
        for s in data.get("skills") or []:
            version, directory = str(s.get("version", "")), root / str(s.get("path", ""))
            digest = skill_digest(directory) if directory.is_dir() else None
            runs = [evidence(r, version, digest) for r in _results(Path(results) if results else None, c["name"], str(s["id"]))]
            download = None
            if downloads and directory.is_dir():
                name = f"{s['id']}-{version}.zip"
                target = Path(downloads) / c["name"] / name
                package_skill(directory, str(s["id"]), target)
                download = {"file": f"{c['name']}/{name}", "sha256": "sha256:" + hashlib.sha256(target.read_bytes()).hexdigest()}
            found.append({
                "collection": c["name"], "repo": c.get("repo"), "public": bool(c.get("public")), "id": str(s["id"]), "version": version,
                "category": str(s.get("category", "")), "description": " ".join(str(s.get("description", "")).split()),
                "installs": [str(a) for a in s.get("agents") or []], "requires": [str(t) for t in s.get("requires_tools") or []],
                "evidence": {"state": overall(runs), "models": runs}, "download": download,
            })
    return found


# --- rendering -------------------------------------------------------------------------


def _domain_chip(name: str, d: dict[str, Any], threshold: float) -> str:
    ok = d["runs"] > 0 and not d["errors"] and d["passed_runs"] / d["runs"] >= threshold
    errors = " (%d errors)" % d["errors"] if d["errors"] else ""
    label = esc(DOMAIN_LABEL.get(name, name.capitalize()))
    return f'<span class="{"" if ok else "no"}">{label} {d["passed_runs"]}/{d["runs"]}{errors}</span>'


def _uplift_line(r: dict[str, Any]) -> str:
    """What the skill adds over the bare model on the same tasks."""
    base, tasks = r.get("baseline"), r.get("domains", {}).get("tasks")
    if not base or not tasks or r.get("uplift") is None:
        return ""
    points = round(r["uplift"] * 100)
    verdict = f"+{points} points" if points > 0 else ("no uplift measured" if points == 0 else f"{points} points")
    cls = "up" if points > 0 else "flat"
    return (f'<div class="uplift {cls}">Tasks {tasks["passed_runs"]}/{tasks["runs"]} with the skill, '
            f'{base["passed_runs"]}/{base["runs"]} without · <b>{verdict}</b></div>')


def _model_block(m: dict[str, Any]) -> str:
    state, r = m["state"], m.get("result") or {}
    ran = r.get("skill", {})
    head = f'<div class="model"><span class="mono">{esc(str(r.get("model", "")))}</span> <span class="mstate {state}">{LABEL[state]}</span></div>'
    if state == "stale":
        return head + f'<div class="note">Run on v{esc(str(ran.get("version", "?")))} and a different skill content. It says nothing about this version.</div>'
    chips = "".join(_domain_chip(n, d, r.get("threshold", 1)) for n, d in r.get("domains", {}).items())
    out = head + f'<div class="dom">{chips}</div>' + _uplift_line(r)
    flat = r.get("non_discriminating") or []
    if flat:
        out += f'<div class="note">Also passed without the skill: {esc(", ".join(flat))}. Those cases do not show what the skill adds.</div>'
    fails = r.get("failures", [])[:3]
    if state in ("failed", "incomplete") and fails:
        out += '<div class="note">' + "<br>".join(esc(f'{f["case"]} #{f["repeat"]}: {f["detail"]}') for f in fails) + "</div>"
    out += f'<small>{esc(str(r.get("date", ""))[:10])} · {esc(str(r.get("repeats", "?")))} repeats</small>'
    return out


def _evidence_box(ev: dict[str, Any]) -> str:
    state = ev["state"]
    inner = f'<div class="row"><span style="display:inline-flex;align-items:center;gap:6px">{SHIELD}agent-suite tests</span><span class="badge">{LABEL[state]}</span></div>'
    if state == "untested":
        inner += '<div class="note">No recorded run yet.</div>'
    inner += "".join(_model_block(m) for m in ev.get("models", []))
    return f'<div class="ev {state}">{inner}</div>'


def _card(s: dict[str, Any], downloads_href: str) -> str:
    text = " ".join([s["id"], s["collection"], s["category"], s["description"]]).lower()
    requires = (f'<div style="font-size:13px;color:var(--m1)">Requires {" ".join(f"<code>{esc(t)}</code>" for t in s["requires"])}</div>' if s["requires"] else "")
    installs = "".join(f"<span>{esc(a)}</span>" for a in s["installs"]) or "<span>not stated</span>"
    dl = s.get("download")
    action = (f'<a class="dl" href="{esc(downloads_href)}/{esc(dl["file"])}" download>Download v{esc(s["version"])} (zip)</a>'
              f'<small title="SHA-256 of the zip; sha256sum on the downloaded file must match">{esc(dl["sha256"][:19])}…</small>' if dl else "")
    return (f'<article class="card" data-coll="{esc(s["collection"])}" data-text="{esc(text)}">'
            f'<div class="top"><span class="ico">{DOC_ICON}</span><div style="min-width:0"><h3>{esc(s["id"])}</h3>'
            f'<div class="meta">{esc(s["collection"])} · {esc(s["category"])}</div></div><span class="ver">v{esc(s["version"])}</span></div>'
            f'<p>{esc(s["description"])}</p>{requires}{_evidence_box(s["evidence"])}'
            f'<div><div class="label">Installs into</div><div class="tags">{installs}</div></div>'
            + (f'<div class="actions">{action}</div>' if action else "") + "</article>")


def _install(collections: list[dict[str, Any]], has_downloads: bool) -> str:
    """Install help. A clone command is shown only for a collection marked public: a private repository cannot be cloned by readers."""
    blocks = []
    for c in collections:
        if c.get("public") and c.get("repo"):
            root = Path(c["path"])
            cmd = f"git clone {c['repo']}\ncd {c['repo'].rstrip('/').rsplit('/', 1)[-1]}\n" + (
                "python tools/skills.py install --all --agent claude-code" if (root / "tools" / "skills.py").is_file()
                else "# then follow the collection's README for the installer")
            blocks.append(f'<div><div class="label">{esc(c["name"])} · public repository</div><pre>{esc(cmd)}</pre></div>')
    if has_downloads:
        blocks.append('<div><div class="label">From this portal: no repository access needed</div>'
                      "<pre>" + esc("# download a skill's zip from its card, then unpack it into your agent's skills folder\n"
                                    "unzip <skill>-<version>.zip -d ~/.claude/skills        # Claude Code\n"
                                    "sha256sum <skill>-<version>.zip                        # must equal the digest on the card") + "</pre></div>")
    return "".join(blocks) or '<p class="empty">Install commands are listed in each collection\'s README.</p>'


def skills_page(
    catalog: list[dict[str, Any]], collections: list[dict[str, Any]], agents: int, title: str = "Agent-suite", downloads_href: str = "downloads"
) -> str:
    names = list(dict.fromkeys(s["collection"] for s in catalog))
    passed = sum(s["evidence"]["state"] == "passed" for s in catalog)
    targets = len({a for s in catalog for a in s["installs"]})
    chips = '<button type="button" class="chip" data-coll="all" aria-pressed="true">All</button>' + "".join(
        f'<button type="button" class="chip" data-coll="{esc(n)}" aria-pressed="false">{esc(n)}</button>' for n in names)
    cards = "".join(_card(s, downloads_href) for s in catalog) or '<p class="empty">No skills found.</p>'
    steps = (("Described", "One SKILL.md per skill, and a registry entry whose id, version and description match its front matter."),
             ("Checked", "The collection's own validator and registry checks run on every change."),
             ("Passed agent-suite tests", "Triggering and tasks on a model. The run is recorded with the skill version, a hash of SKILL.md, the model and the date. Each task also runs without the skill, so the card shows what the skill adds. A changed skill is untested again."),
             ("Versioned", "Each skill carries its own version, and the evidence belongs to that version."))
    steps_html = "".join(f'<li class="{"dark" if i == 3 else ""}"><div class="n">0{i + 1}</div><h3>{esc(t)}</h3><p>{esc(d)}</p></li>' for i, (t, d) in enumerate(steps))
    body = (
        f'<main><div class="wrap"><section class="hero"><div><span class="pill"><i></i>Verified agent skills</span>'
        f'<h1>Skills for your agents, with the evidence to trust them.</h1>'
        f'<p class="lead">Browse agent skills, see how each one did in the agent-suite tests, and install it in your own agent.</p>'
        f'<a class="btn" href="#catalog">Browse skills</a> <a class="btn alt" href="#evidence">How we verify</a></div>'
        f'<div><div class="stats"><h2>Tested by agent-suite</h2><div class="statgrid">'
        f'<div class="stat"><b>{len(catalog)}</b><span>Skills</span></div><div class="stat"><b>{passed}</b><span>Passed</span></div>'
        f'<div class="stat"><b>{len(names)}</b><span>Collections</span></div><div class="stat"><b>{targets}</b><span>Agents to install into</span></div></div></div></div></section></div>'
        f'<section id="catalog" class="band"><div class="wrap sect"><h2 class="t">Catalog</h2>'
        f'<p class="sub">A skill is marked as passed only when it has passed the agent-suite tests on the version shown. {agents} running agent(s) are listed under <a href="agents.html">Agents</a>.</p>'
        f'<div class="chips" role="group" aria-label="Filter by collection">{chips}</div><div class="grid">{cards}</div>'
        f'<p id="none" class="empty" hidden>No skill matches.</p></div></section>'
        f'<section id="evidence" class="wrap sect"><h2 class="t">How a skill earns its place</h2>'
        f'<p class="sub">A skill is plain Markdown any agent can read. It is shown as passed only after the agent-suite test suite has run it and the result has been recorded.</p>'
        f'<ol class="steps">{steps_html}</ol></section>'
        f'<section id="install" class="wrap sect" style="padding-top:0"><h2 class="t">Install in your agent</h2>'
        f'<p class="sub">Skills install into your agent\'s skills folder.</p><div class="inst">{_install(collections, any(s.get("download") for s in catalog))}</div></section></main>'
        f'<footer><div class="wrap">Generated from the skill registries and the recorded agent-suite results.</div></footer>')
    return shell(title, body, "skills", script=True, search=True)
