"""Checking the running farm: every agent against its deployment record, then the portal page."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from agent_factory import FactoryError
from agent_spec import read_farm

from ..registry import add as registry_add, entries as registry_entries, portal as registry_portal
from ..skills_portal import load_catalog, skills_page


def _write_portal(farm: dict[str, Any], out: Path) -> None:
    portal_dir = out / "portal"
    portal_dir.mkdir(parents=True, exist_ok=True)
    title, skills = farm["portal"]["title"], farm.get("skills")
    pages = {"index.html": registry_portal(out / "registry", title)}
    if skills:
        catalog = load_catalog(skills["collections"], skills["results"], portal_dir / "downloads")
        pages = {"index.html": skills_page(catalog, skills["collections"], len(registry_entries(out / "registry")), title),
                 "agents.html": registry_portal(out / "registry", "Agents", nav=True)}
    for name, text in pages.items():
        (portal_dir / name).write_text(text, encoding="utf-8")
        (portal_dir / name).chmod(0o644)


def check(farm_dir: str | Path, environ: dict[str, str]) -> list[tuple[str, str, list[str]]]:
    """Check every agent on this host, record the result and refresh the portal. Returns (name, state, problems)."""
    out = Path(farm_dir).resolve()
    try:
        farm = read_farm(out).model_dump()  # the contract readers rely on (agent_spec, ADR 0020 S2); extras kept
    except ValueError as exc:
        raise FactoryError(str(exc)) from exc
    results = []
    for agent in farm["agents"]:
        entry = registry_add(out / "agents" / agent["name"], out / "registry", url=f"http://127.0.0.1:{agent['port']}",
                             token=environ.get(agent["token_env"], ""))
        results.append((agent["name"], entry["status"]["state"], entry["status"]["problems"]))
    _write_portal(farm, out)
    return results
