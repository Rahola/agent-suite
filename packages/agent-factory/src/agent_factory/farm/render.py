"""Writing the farm directory (``render``) from a farm file."""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

from agent_spec import Deployment, approver_env, needs_approver

from .check import _write_portal
from .compose import NOTE, compose
from .config import load
from .edge import _terraform
from .systemd import _systemd


def render(farm_file: str | Path, out: str | Path) -> tuple[dict[str, Any], list[Deployment], list[str]]:
    """Write the farm directory. Returns the farm, its deployments and the files written."""
    from agent_ops import registry_add  # imported here: agent-ops imports the factory (ADR 0020, until S5c)

    farm, deployments = load(farm_file)
    out = Path(out).resolve()
    files: dict[str, str] = {}
    files["compose.yaml"] = NOTE.format(name=farm["name"]) + json.dumps(compose(farm, deployments), indent=2) + "\n"
    env = ["# Copy to .env, chmod 600, and fill in. Do not commit .env.",
           "# From: terraform -chdir=cloudflare output -raw tunnel_token", "TUNNEL_TOKEN="]
    for d in deployments:
        env += [f"# Bearer token callers send to {d.name} (e.g. openssl rand -hex 32)", f"{d.platform['token_env']}="]
        if needs_approver(d):
            env += [f"# Approver's token for {d.name}'s /approvals; must differ from the caller token. Before the first start:",
                    f"#   mkdir -p approvals/{d.name} && sudo chown 10001:10001 approvals/{d.name}",
                    f"{approver_env(d.name)}="]
    for name in dict.fromkeys(n for d in deployments for n in d.pass_env):
        env += [f"# Credential used by: {', '.join(d.name for d in deployments if name in d.pass_env)}", f"{name}="]
    for name in dict.fromkeys(n for s in farm["tool_servers"] for n in s["pass_env"]):
        env += [f"# Credential used by tool server(s): {', '.join(s['name'] for s in farm['tool_servers'] if name in s['pass_env'])}", f"{name}="]
    if farm.get("studio"):
        env += ["# The studio's Access audience tag, from: terraform -chdir=cloudflare output -raw studio_aud", "STUDIO_ACCESS_AUD="]
        env += [f"# For the studio (studio.pass_env): a key's path inside the studio, e.g. /studio/keys/..., or an API key",
                *(f"{n}=" for n in farm["studio"].get("pass_env", []) if n not in {x for d in deployments for x in d.pass_env})]
    files[".env.example"] = "\n".join(env) + "\n"
    for s in farm["tool_servers"]:
        files[f"tools/{s['name']}.py"] = Path(s["script"]).read_text(encoding="utf-8")
    files[".gitignore"] = ".env\nregistry/\nportal/\napprovals/\n" + ("studio/keys/\nstudio/runs/\n" if farm.get("studio") else "")
    for d in deployments:
        files[f"agents/{d.name}/deployment.json"] = json.dumps(asdict(d), indent=2, ensure_ascii=False) + "\n"
    files.update(_terraform(farm, deployments))
    files.update(_systemd(farm, out))
    summary = {**farm, "agents": [{"name": d.name, "hostname": d.platform["hostname"], "port": d.port,
                                   "token_env": d.platform["token_env"], "model": d.model, "image": d.image}
                                  for d in deployments]}
    files["farm.json"] = json.dumps(summary, indent=2, ensure_ascii=False) + "\n"
    for name, text in files.items():
        (out / name).parent.mkdir(parents=True, exist_ok=True)
        (out / name).write_text(text, encoding="utf-8")
    # A first portal page, so the portal has something to serve before the first check.
    for d in deployments:
        registry_add(out / "agents" / d.name, out / "registry", check=False)
    _write_portal(farm, out)
    return farm, deployments, sorted(files) + ["portal/index.html"]
