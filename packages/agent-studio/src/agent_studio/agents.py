"""The farm's agents as the studio sees them: what the registry says, and how to call them.

The studio is one more caller of each agent's HTTP API (ADR 0019 decision 1). Run tokens are
read from the environment by the names the farm gave them, and never leave the server.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from agent_factory import registry_entries

NAME = re.compile(r"^[a-z0-9][a-z0-9-]*$")
APPROVAL_ID = re.compile(r"^apr-[0-9a-f]{24}$")
RUN_TIMEOUT = 300.0  # a run with a real model can take minutes


class AgentError(RuntimeError):
    """The agent could not be reached, or refused the request."""


@dataclass
class Agent:
    name: str
    hostname: str
    model: str
    base_url: str
    token_env: str
    entry: dict[str, Any]  # the registry entry: card, status, bundle digest

    @property
    def status(self) -> str:
        return (self.entry.get("status") or {}).get("state", "unverified")


class Farm:
    """A rendered farm directory (``agent-factory farm render``), read-only."""

    def __init__(self, directory: str | Path, environ: dict[str, str], via: str = "compose"):
        if via not in ("compose", "local"):
            raise ValueError("via must be compose (inside the farm's network) or local (127.0.0.1 ports)")
        self.directory, self.environ, self.via = Path(directory), environ, via

    def agents(self) -> list[Agent]:
        try:
            farm = json.loads((self.directory / "farm.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise AgentError(f"{self.directory} is not a rendered farm: {exc}") from exc
        entries = {(e["name"]): e for e in registry_entries(self.directory / "registry") if e.get("target") == "farm"}
        out = []
        for a in farm.get("agents", []):
            if not NAME.match(str(a.get("name", ""))):
                continue
            base = f"http://{a['name']}:8080" if self.via == "compose" else f"http://127.0.0.1:{int(a['port'])}"
            out.append(Agent(a["name"], a.get("hostname", ""), a.get("model", ""), base, a["token_env"],
                             entries.get(a["name"], {})))
        return out

    def agent(self, name: str) -> Agent | None:
        return next((a for a in self.agents() if a.name == name), None) if NAME.match(name) else None

    def _call(self, agent: Agent, path: str, body: dict[str, Any] | None = None, timeout: float = 30.0) -> Any:
        token = self.environ.get(agent.token_env, "")
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        data = None
        if body is not None:
            data, headers["Content-Type"] = json.dumps(body).encode(), "application/json"
        request = urllib.request.Request(agent.base_url + path, data=data, headers=headers,
                                         method="POST" if data is not None else "GET")
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return json.loads(response.read())
        except urllib.error.HTTPError as exc:
            try:
                detail = json.loads(exc.read()).get("error", "")
            except (json.JSONDecodeError, AttributeError, ValueError):
                detail = ""
            raise AgentError(f"{agent.name} answered HTTP {exc.code}" + (f": {detail}" if detail else "")) from exc
        except (urllib.error.URLError, TimeoutError, ConnectionError, json.JSONDecodeError) as exc:
            raise AgentError(f"{agent.name} cannot be reached: {getattr(exc, 'reason', exc)}") from exc

    def run(self, agent: Agent, task: str) -> dict[str, Any]:
        """The agent's answer and trace for ``task``."""
        return self._call(agent, "/run", {"task": task}, timeout=RUN_TIMEOUT)

    def approval(self, agent: Agent, request_id: str) -> dict[str, Any]:
        """A held call's status and result, read with the run token (ADR 0018 decision 4)."""
        if not APPROVAL_ID.match(request_id):
            raise AgentError("not an approval request id")
        return self._call(agent, f"/approvals/{request_id}")


def approver_env(agent: str) -> str:
    """The variable holding an agent's approver token: the name the farm gives it (ADR 0018)."""
    from agent_factory import approver_env as farm_approver_env

    return farm_approver_env(agent)


def decide(farm: Farm, agent: Agent, request_id: str, decision: str, by: str, digest: str, note: str, config) -> dict[str, Any]:
    """Approve or deny a held call with the agent's approver token, held on the server (ADR 0019 decision 5).

    ``by`` must have the ``calls`` right for this agent in ``config`` (studio.yaml): the check is here, not
    only in the page that calls this, so no caller can decide without it.
    """
    user = config.user(by)
    if "calls" not in user.may or agent.name not in user.calls:
        raise AgentError(f"{by} may not decide {agent.name}'s held calls: studio.yaml gives no 'calls' right for it")
    if not APPROVAL_ID.match(request_id):
        raise AgentError("not an approval request id")
    if decision not in ("approve", "deny"):
        raise AgentError("decide approve or deny")
    token = farm.environ.get(approver_env(agent.name), "")
    if not token:
        raise AgentError(f"the studio has no approver token for {agent.name} (${approver_env(agent.name)})")
    body = {"decision": decision, "by": by, "note": note}
    if decision == "approve":
        body["digest"] = digest  # the call the person was shown, and nothing else
    request = urllib.request.Request(f"{agent.base_url}/approvals/{request_id}", data=json.dumps(body).encode(),
                                     headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                                     method="POST")
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as exc:
        try:
            detail = json.loads(exc.read()).get("error", "")
        except (json.JSONDecodeError, AttributeError, ValueError):
            detail = ""
        raise AgentError(f"{agent.name} answered HTTP {exc.code}" + (f": {detail}" if detail else "")) from exc
    except (urllib.error.URLError, TimeoutError, ConnectionError, json.JSONDecodeError) as exc:
        raise AgentError(f"{agent.name} cannot be reached: {getattr(exc, 'reason', exc)}") from exc
