"""Stage 3: put an agent image into service on a target platform.

A deployment is described once, platform-neutrally. A target module turns
that description into the files its platform needs. After the agent is up,
``smoke`` checks that what runs is what was built, and that it is not in
test mode.
"""

from __future__ import annotations

import importlib
import json
import re
import urllib.error
import urllib.request
from dataclasses import asdict
from pathlib import Path
from typing import Any

from agent_spec import Deployment, load_manifest, load_spec, verify_bundle

from .build import FactoryError
from .image import default_tag, image_ref

TARGETS = {"compose": "agent_factory.targets.compose", "cloudrun": "agent_factory.targets.cloudrun"}
FARM = "farm"  # several agents on one host; described here, but written by agent_factory.farm
LOCAL = ("compose", FARM)  # targets whose agents answer on this host at bind:port
ENV_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
MODEL_REF = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/@-]*$")




def describe_deployment(
    bundle: str | Path,
    target: str,
    model: str,
    image: str | None = None,
    port: int = 8080,
    bind: str = "127.0.0.1",
    require_token: bool = True,
    pass_env: list[str] | None = None,
    platform: dict[str, Any] | None = None,
) -> Deployment:
    problems = verify_bundle(bundle)
    if problems:
        raise FactoryError("the bundle cannot be deployed", problems)
    if target not in TARGETS and target != FARM:
        raise FactoryError(f"unknown target {target!r}; available: {', '.join(sorted(TARGETS))}")
    if not MODEL_REF.match(model):
        raise FactoryError(f"model {model!r} is not a valid 'profile:model' reference")
    if not 1 <= port <= 65535:
        raise FactoryError(f"port {port} is out of range")
    if not re.match(r"^[0-9A-Fa-f.:]+$", bind):
        raise FactoryError(f"bind address {bind!r} is not an IP address")
    names = list(dict.fromkeys(pass_env or []))
    for name in names:
        if not ENV_NAME.match(name):
            raise FactoryError(f"{name!r} is not a valid environment variable name")
    manifest = load_manifest(bundle)
    spec = load_spec(Path(bundle) / "agent.yaml")
    gate = manifest["gate"]
    card = {
        "description": spec.metadata.description,
        "owner": spec.metadata.owner,
        "out_of_scope": list(spec.purpose.out_of_scope),
        "tools": [{"name": g.name, "requires_approval": g.requires_approval} for g in spec.tools],
        "budgets": spec.budgets.model_dump(),
        "gate": {"domains": gate["domains"], "manual_controls": gate["manual_controls"],
                 "behaviour_tested": gate["behaviour_tested"]},
    }
    deployment = Deployment(
        name=manifest["name"], version=manifest["version"],
        image=image_ref(image or default_tag(manifest), "image"),
        bundle_digest=manifest["digest"], spec_sha256=gate["spec_sha256"],
        policy=gate["policy"], target=target, model=model, port=port, bind=bind,
        require_token=require_token, pass_env=names, principal=spec.identity.principal,
        platform=dict(platform or {}), card=card,
    )
    validate = getattr(importlib.import_module(TARGETS[target]), "validate", None) if target in TARGETS else None
    problems = validate(deployment) if validate else []
    if problems:
        raise FactoryError(f"the deployment is not valid for target {target}", problems)
    return deployment


def write_deployment(deployment: Deployment, out: str | Path) -> list[str]:
    """Render the target's files plus deployment.json. Returns the file names written."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    files: dict[str, str] = importlib.import_module(TARGETS[deployment.target]).render(deployment)
    files["deployment.json"] = json.dumps(asdict(deployment), indent=2, ensure_ascii=False) + "\n"
    for name, text in files.items():
        (out / name).parent.mkdir(parents=True, exist_ok=True)
        (out / name).write_text(text, encoding="utf-8")
    return sorted(files)


def _get(url: str, token: str, timeout: float, body: dict[str, Any] | None = None) -> Any:
    """The factory's one HTTP JSON call (ADR 0020 S7): GET, or POST ``body``. Raises urllib's errors for ``smoke``."""
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    data = None
    if body is not None:
        data, headers["Content-Type"] = json.dumps(body).encode(), "application/json"
    with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=headers), timeout=timeout) as response:
        return json.loads(response.read())


def smoke(url: str, expected: dict[str, Any], token: str = "", task: str | None = None, timeout: float = 30.0) -> list[str]:
    """Check a running agent against what was built. Returns the problems found."""
    base = url.rstrip("/")
    try:
        if _get(base + "/healthz", "", timeout).get("status") != "ok":
            return ["health check did not answer ok"]
        card = _get(base + "/agent", token, timeout)
    except urllib.error.HTTPError as exc:
        hint = " (wrong or missing token)" if exc.code == 401 else ""
        return [f"{base}: HTTP {exc.code}{hint}"]
    except (urllib.error.URLError, TimeoutError, ConnectionError, json.JSONDecodeError) as exc:
        return [f"cannot reach {base}: {getattr(exc, 'reason', exc)}"]

    problems = []
    if card.get("name") != expected["name"]:
        problems.append(f"serves agent {card.get('name')!r}, expected {expected['name']!r}")
    if card.get("bundle_digest") != expected["bundle_digest"]:
        problems.append(f"runs bundle {card.get('bundle_digest')}, but {expected['bundle_digest']} was built and tested")
    if card.get("test_mode"):
        problems.append("test mode is ON: a caller can replace the model with a script; redeploy without AGENT_TEST_MODE")
    if not card.get("model"):
        problems.append("no model is configured; set AGENT_MODEL")
    elif expected.get("model") and card["model"] != expected["model"] and not card["model"].startswith(expected["model"] + ":"):
        problems.append(f"runs model {card['model']!r}, expected {expected['model']!r}")
    if expected.get("require_token") and not token:
        try:
            _get(base + "/agent", "", timeout)
            problems.append("answers without a token although one is required; set AGENT_TOKEN on the agent")
        except urllib.error.HTTPError:
            pass
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            pass
    if task and not problems:
        try:
            answer = _get(base + "/run", token, max(timeout, 300), body={"task": task})
            if not str(answer.get("output", "")).strip():
                problems.append("the agent returned an empty answer to the smoke task")
        except urllib.error.HTTPError as exc:
            problems.append(f"smoke task failed: HTTP {exc.code}: {exc.read().decode('utf-8', 'replace')[:200]}")
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            problems.append(f"smoke task failed: {getattr(exc, 'reason', exc)}")
    return problems
