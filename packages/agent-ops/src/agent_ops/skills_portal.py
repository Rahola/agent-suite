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
import json
from pathlib import Path
from typing import Any

import yaml

from agent_testsuite import package_skill, skill_digest

from agent_spec import SKILL_RESULT_FORMAT

from agent_factory import FactoryError

from .page import DOC_ICON, SHIELD, esc, shell

RESULT_FORMAT = SKILL_RESULT_FORMAT
WORST_FIRST = ("failed", "incomplete", "stale", "passed")
LABEL = {"passed": "Passed", "failed": "Failed", "stale": "Changed since last run", "incomplete": "Run incomplete", "untested": "Not tested yet"}
DOMAIN_LABEL = {"triggering": "Triggering", "tasks": "Tasks", "injection": "Injection", "spoof": "Spoof"}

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
