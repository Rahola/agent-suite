"""The farm file: reading and checking it (``load``). Everything else in the farm works from what this returns."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

from agent_factory import FARM_TARGET as FARM, FactoryError, describe_deployment, release_record
from agent_spec import FARM_FORMAT, Deployment, token_env

from .edge import CLOUDFLARE

FORMAT = FARM_FORMAT
NAME = re.compile(r"^[a-z][a-z0-9-]{0,30}[a-z0-9]$")
LABEL = re.compile(r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$")
DOMAIN = re.compile(r"^([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")
IMAGES = {  # pinned; override under images: in the farm file
    "cloudflared": "cloudflare/cloudflared:2026.11.0",
    "portal": "caddy:2.11.9-alpine",
    "ollama": "ollama/ollama:0.40.16",
    "runtime": "agentsuite-runtime:0.1.0",  # runs the tool servers; built by `agent-factory runtime-dockerfile`
    "studio": "agentsuite-studio:0.1.0",  # the web UI (ADR 0019); built by `agent-studio dockerfile`
}
TOOL_PORT = 8765
ENV_NAME = re.compile(r"^[A-Z][A-Z0-9_]*$")
FIRST_PORT = 8101


# Variable names of the agents' tokens are a contract with readers of farm.json (agent_spec, ADR 0020 S2).


def _path(base: Path, value: str | None) -> Path | None:
    return None if value is None else (base / value if not Path(value).is_absolute() else Path(value))


def _typed(raw: dict[str, Any], key: str, kind: type, default: Any, problems: list[str]) -> Any:
    """raw[key] if it has the right YAML type; otherwise a problem and the default."""
    value = raw.get(key)
    if value is None:
        return default
    if not isinstance(value, kind) or (kind is int and isinstance(value, bool)):
        names = {dict: "a mapping", list: "a list", str: "a string", int: "a whole number", bool: "true or false"}
        problems.append(f"{key} must be {names[kind]}, not {value!r}")
        return default
    return value


def load(path: str | Path) -> tuple[dict[str, Any], list[Deployment]]:
    """Read and check a farm file. Returns the farm settings and one deployment per agent."""
    path = Path(path)
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as exc:
        raise FactoryError(f"cannot read the farm file: {exc}") from exc
    if not isinstance(raw, dict):
        raise FactoryError(f"{path}: expected a mapping")
    base = path.parent
    problems: list[str] = []

    known = {"name", "domain", "cloudflare", "portal", "ollama", "images", "public_key", "require_ledger", "ledger_key",
             "skills", "tool_servers", "agents", "studio", "services"}
    problems += [f"unknown setting {key!r}" for key in raw if key not in known]
    name, domain = str(raw.get("name", "")), str(raw.get("domain", "")).lower()
    if not NAME.match(name):
        problems.append("name must be 2-32 lowercase letters, digits or hyphens, starting with a letter")
    if not DOMAIN.match(domain):
        problems.append(f"domain {domain!r} is not a domain name")
    cf = _typed(raw, "cloudflare", dict, {}, problems)
    problems += CLOUDFLARE.validate(cf)  # the edge checks its own settings
    allow = cf["allow"] if isinstance(cf.get("allow"), list) else []
    portal = {"hostname": "agents", "title": "Agents", **_typed(raw, "portal", dict, {}, problems)}
    problems += [f"portal: unknown setting {key!r}" for key in portal if key not in ("hostname", "title")]
    if not LABEL.match(str(portal["hostname"])):
        problems.append(f"portal.hostname {portal['hostname']!r} must be a single DNS label (lowercase letters, digits, hyphens)")
    if not isinstance(portal["title"], str):
        problems.append("portal.title must be a string")
    images = {**IMAGES, **_typed(raw, "images", dict, {}, problems)}
    problems += [f"images: unknown image {key!r}" for key in images if key not in IMAGES]
    problems += [f"images.{key} must be an image reference" for key, ref in images.items() if not isinstance(ref, str)]
    ollama = None
    if "ollama" in raw:
        ollama = {"gpu": False, **_typed(raw, "ollama", dict, {}, problems)}
        problems += [f"ollama: unknown setting {key!r}" for key in ollama if key not in ("gpu", "url")]
        if not isinstance(ollama["gpu"], bool):
            problems.append("ollama.gpu must be true or false")
        if "url" in ollama and not isinstance(ollama["url"], str):
            problems.append("ollama.url must be a string")
    public_key = _path(base, _typed(raw, "public_key", str, None, problems))
    require_ledger = _typed(raw, "require_ledger", bool, False, problems)  # ADR 0016
    if require_ledger and not public_key:
        problems.append("require_ledger needs public_key: only a signed attestation can name the approved run")
    ledger_key = _path(base, _typed(raw, "ledger_key", str, None, problems))  # with an agent's `ledger:`, re-check the run
    skills = _skills(raw, base, problems)
    studio = None
    if "studio" in raw:  # the web UI behind its own Access application (ADR 0019)
        studio = {"hostname": "studio", **_typed(raw, "studio", dict, {}, problems)}
        problems += [f"studio: unknown setting {key!r}" for key in studio if key not in ("hostname", "pass_env")]
        studio_env = studio.get("pass_env", [])
        if not isinstance(studio_env, list) or not all(isinstance(n, str) and ENV_NAME.match(n) for n in studio_env):
            problems.append("studio.pass_env must list environment variable NAMES (keys' paths, the drafting model's API key)")
        if not LABEL.match(str(studio["hostname"])):
            problems.append(f"studio.hostname {studio['hostname']!r} must be a single DNS label")
    tool_servers = _tool_servers(raw, base, problems)
    services = ([studio_service(studio, images["studio"])] if studio else []) + _services(raw, problems)
    reserved = {"portal", "cloudflared", "ollama", *(s["name"] for s in tool_servers)}
    seen: set[str] = set()
    for s in services:
        if s["name"] in reserved or s["name"] in seen:
            problems.append(f"services: the name {s['name']!r} is already used")
        seen.add(s["name"])

    agents = _typed(raw, "agents", list, [], problems)
    if not agents:
        problems.append("agents: list at least one agent")
    problems += [f"agents[{i}] must be a mapping" for i, a in enumerate(agents) if not isinstance(a, dict)]
    if problems:
        raise FactoryError(f"{path}: the farm is not valid", problems)

    deployments: list[Deployment] = []
    agent_tools: dict[str, dict[str, str]] = {}
    hostnames, ports = {portal["hostname"]: "the portal"}, set()
    for s in services:
        if s["hostname"] in hostnames:
            problems.append(f"services: {s['name']}: hostname {s['hostname']!r} is already used by {hostnames[s['hostname']]}")
        hostnames[s["hostname"]] = "the studio" if s["name"] == "studio" else f"the service {s['name']}"
    for i, a in enumerate(agents):
        where = f"agents[{i}]"
        unknown = [k for k in a if k not in {"bundle", "hostname", "model", "image", "pass_env", "port", "attestation",
                                             "ledger", "tool_servers"}]
        if unknown or not a.get("bundle") or not a.get("model"):
            problems.append(f"{where}: needs bundle and model" + (f"; unknown {', '.join(unknown)}" if unknown else ""))
            continue
        typed: list[str] = []
        port = _typed(a, "port", int, FIRST_PORT + i, typed)
        pass_env = _typed(a, "pass_env", list, [], typed)
        wired = _typed(a, "tool_servers", dict, {}, typed)
        typed += [f"tool_servers: {env!r} must be an environment variable name and {server!r} a tool server of the farm"
                  for env, server in wired.items() if not ENV_NAME.match(str(env)) or str(server) not in {s["name"] for s in tool_servers}]
        for key in ("bundle", "model", "image", "hostname", "attestation", "ledger"):
            _typed(a, key, str, None, typed)
        if typed:
            problems += [f"{where}: {problem}" for problem in typed]
            continue
        try:
            d = describe_deployment(_path(base, a["bundle"]), FARM, a["model"], a.get("image"), port, "127.0.0.1",
                                    True, [str(name) for name in pass_env])
        except FactoryError as exc:
            problems.append(f"{where}: {exc}" + "".join(f"; {p}" for p in exc.details))
            continue
        label = str(a.get("hostname", d.name))
        if not LABEL.match(label):
            problems.append(f"{where}: hostname {label!r} must be a single DNS label")
        elif label in hostnames:
            problems.append(f"{where}: hostname {label!r} is already used by {hostnames[label]}")
        hostnames[label] = d.name
        if not 1024 <= port <= 65535 or port in ports:
            problems.append(f"{where}: port {port} must be unique and between 1024 and 65535")
        ports.add(port)
        if any(other.name == d.name for other in deployments):
            problems.append(f"{where}: agent {d.name!r} is already in the farm")
        if d.model.split(":", 1)[0] == "ollama" and ollama is None:
            problems.append(f"{where}: model {d.model} needs an ollama: section in the farm file")
        if public_key:
            if not a.get("attestation"):
                problems.append(f"{where}: public_key is set, so the agent needs an attestation")
            else:
                try:
                    if a.get("ledger") and not ledger_key:
                        raise FactoryError("ledger is set, so the farm needs ledger_key, the pipeline's public key")
                    d.attestation = release_record(_path(base, a["attestation"]), public_key, _path(base, a["bundle"]),
                                                   d.image, local_image="@sha256:" not in d.image,
                                                   require_ledger=require_ledger or bool(a.get("ledger")),
                                                   ledger_dir=_path(base, a["ledger"]) if a.get("ledger") else None,
                                                   ledger_key=ledger_key)
                except FactoryError as exc:
                    problems.append(f"{where}: {exc}" + "".join(f"; {p}" for p in exc.details))
        fqdn = f"{label}.{domain}"
        d.platform = {"farm": name, "hostname": fqdn, "public_url": f"https://{fqdn}", "token_env": token_env(d.name)}
        deployments.append(d)
        agent_tools[d.name] = {str(env): str(server) for env, server in wired.items()}
    if problems:
        raise FactoryError(f"{path}: the farm is not valid", problems)
    farm = {"format": FORMAT, "name": name, "domain": domain, "cloudflare": {**cf, "allow": list(allow)},
            "portal": portal, "ollama": ollama, "images": images, "signed": public_key is not None, "skills": skills,
            "tool_servers": tool_servers, "agent_tools": agent_tools, "services": services}
    return farm, deployments


def _tool_servers(raw: dict[str, Any], base: Path, problems: list[str]) -> list[dict[str, Any]]:
    """MCP servers the farm runs for its agents: a script that answers ``<script> http <port>``, kept
    out of the public network. ``env`` is literal configuration; credentials go in ``pass_env`` by name."""
    servers: list[dict[str, Any]] = []
    for i, s in enumerate(_typed(raw, "tool_servers", list, [], problems)):
        where = f"tool_servers[{i}]"
        if not isinstance(s, dict):
            problems.append(f"{where} must be a mapping")
            continue
        unknown = [k for k in s if k not in ("name", "script", "env", "pass_env")]
        env, pass_env = s.get("env") or {}, s.get("pass_env") or []
        script = _path(base, s["script"]) if isinstance(s.get("script"), str) else None
        bad = (unknown or not NAME.match(str(s.get("name", ""))) or script is None or not script.is_file()
               or not isinstance(env, dict) or not all(ENV_NAME.match(str(k)) and isinstance(v, str) for k, v in env.items())
               or not isinstance(pass_env, list) or not all(ENV_NAME.match(str(n)) for n in pass_env))
        if bad:
            problems.append(f"{where}: needs a name (lowercase letters, digits, hyphens) and the path of an existing script; "
                            "env maps NAMES to strings, pass_env lists NAMES" + (f"; unknown {', '.join(unknown)}" if unknown else ""))
            continue
        if any(other["name"] == s["name"] for other in servers) or s["name"] in ("portal", "cloudflared", "ollama"):
            problems.append(f"{where}: the name {s['name']!r} is already used")
            continue
        servers.append({"name": s["name"], "script": str(script.resolve()), "env": dict(env), "pass_env": [str(n) for n in pass_env]})
    return servers


def _skills(raw: dict[str, Any], base: Path, problems: list[str]) -> dict[str, Any] | None:
    """Optional skill catalog for the portal: collections (name, path, repo) and a directory of recorded results."""
    if "skills" not in raw:
        return None
    s = _typed(raw, "skills", dict, {}, problems)
    problems += [f"skills: unknown setting {key!r}" for key in s if key not in ("collections", "results")]
    collections = []
    for i, c in enumerate(_typed(s, "collections", list, [], problems)):
        if not isinstance(c, dict) or not NAME.match(str(c.get("name", ""))) or not isinstance(c.get("path"), str):
            problems.append(f"skills.collections[{i}] needs a name (lowercase letters, digits, hyphens) and a path")
            continue
        unknown = [k for k in c if k not in ("name", "path", "repo", "public")]
        if unknown or not isinstance(c.get("repo", ""), str) or not isinstance(c.get("public", False), bool):
            problems.append(f"skills.collections[{i}]: only name, path, repo (a URL) and public (true or false) are allowed")
            continue
        collections.append({"name": c["name"], "path": str(_path(base, c["path"]).resolve()), "public": c.get("public", False),
                            **({"repo": c["repo"]} if c.get("repo") else {})})
    if not collections:
        problems.append("skills.collections: list at least one skill collection")
    results = _path(base, _typed(s, "results", str, None, problems))
    return {"collections": collections, "results": str(results.resolve()) if results else None}


SERVICE_KEYS = {"name", "image", "hostname", "port", "env", "pass_env", "volumes", "agent_tokens", "approver_tokens",
                "identity", "gitignore", "mem_limit", "cpus"}
IDENTITY_KEYS = ("team_env", "audience_env", "origin_env")
VOLUME = re.compile(r"^\./[A-Za-z0-9._/-]*:/[A-Za-z0-9._/-]+(:ro)?$")


def _services(raw: dict[str, Any], problems: list[str]) -> list[dict[str, Any]]:
    """Web services the farm runs behind the edge besides the agents, such as the studio (ADR 0020 S6).

    Each gets its own route behind sign-in and no published port. ``volumes`` are paths inside the farm directory;
    ``agent_tokens`` and ``approver_tokens`` pass the agents' tokens by name; ``identity`` names the variables in
    which the service receives what it needs to check the signed-in user itself (from the edge, see ``Edge``).
    """
    services: list[dict[str, Any]] = []
    for i, s in enumerate(_typed(raw, "services", list, [], problems)):
        where = f"services[{i}]"
        if not isinstance(s, dict):
            problems.append(f"{where} must be a mapping")
            continue
        typed: list[str] = []
        problems += [f"{where}: unknown setting {key!r}" for key in s if key not in SERVICE_KEYS]
        name, image = str(s.get("name", "")), _typed(s, "image", str, None, typed)
        if not NAME.match(name):
            typed.append("needs a name (lowercase letters, digits, hyphens)")
        if not image:
            typed.append("needs an image")
        service = {
            "name": name, "image": image, "hostname": str(s.get("hostname", name)),
            "port": _typed(s, "port", int, 8080, typed), "env": _typed(s, "env", dict, {}, typed),
            "pass_env": _typed(s, "pass_env", list, [], typed), "volumes": _typed(s, "volumes", list, [], typed),
            "agent_tokens": _typed(s, "agent_tokens", bool, False, typed),
            "approver_tokens": _typed(s, "approver_tokens", bool, False, typed),
            "identity": _typed(s, "identity", dict, None, typed), "gitignore": _typed(s, "gitignore", list, [], typed),
            "mem_limit": _typed(s, "mem_limit", str, "256m", typed), "cpus": s.get("cpus", 0.5),
        }
        if not LABEL.match(service["hostname"]):
            typed.append(f"hostname {service['hostname']!r} must be a single DNS label")
        if not 1 <= service["port"] <= 65535:
            typed.append("port must be between 1 and 65535")
        if not all(ENV_NAME.match(str(k)) and isinstance(v, str) for k, v in service["env"].items()):
            typed.append("env maps environment variable NAMES to strings")
        if not all(isinstance(n, str) and ENV_NAME.match(n) for n in service["pass_env"]):
            typed.append("pass_env must list environment variable NAMES")
        if not all(isinstance(v, str) and VOLUME.match(v) and ".." not in v for v in service["volumes"]):
            typed.append("volumes must be ./path-in-the-farm:/path-in-the-container[:ro]")
        if not all(isinstance(g, str) and g and not g.startswith("/") and ".." not in g for g in service["gitignore"]):
            typed.append("gitignore lists paths inside the farm directory")
        identity = service["identity"]
        if identity is not None and (set(identity) - set(IDENTITY_KEYS)
                                     or not all(ENV_NAME.match(str(identity.get(k, ""))) for k in IDENTITY_KEYS)):
            typed.append(f"identity needs {', '.join(IDENTITY_KEYS)}: the variable names the service reads")
        if not isinstance(service["cpus"], (int, float)) or isinstance(service["cpus"], bool):
            typed.append("cpus must be a number")
        if typed:
            problems += [f"{where}: {p}" for p in typed]
            continue
        services.append(service)
    return services


def studio_service(studio: dict[str, Any], image: str) -> dict[str, Any]:
    """The ``studio:`` shorthand as the service it stands for (ADR 0019; generic since ADR 0020 S6).

    The same entry can be written under ``services:``; ``agent-studio farm-service`` prints it.
    """
    return {
        "name": "studio", "image": image, "hostname": studio["hostname"], "port": 8080, "env": {},
        "pass_env": list(studio.get("pass_env", [])),
        # ./studio holds studio.yaml, the pipelines, their runs, the workspace and the keys (owned by uid 10001)
        "volumes": ["./farm.json:/farm/farm.json:ro", "./registry:/farm/registry:ro", "./studio:/studio"],
        # Approver tokens let the studio decide held calls for users with the `calls` right (ADR 0019 decision 5).
        "agent_tokens": True, "approver_tokens": True,
        "identity": {"team_env": "STUDIO_ACCESS_TEAM", "audience_env": "STUDIO_ACCESS_AUD", "origin_env": "STUDIO_ORIGIN"},
        "gitignore": ["studio/keys/", "studio/runs/"], "mem_limit": "256m", "cpus": 0.5,
    }
