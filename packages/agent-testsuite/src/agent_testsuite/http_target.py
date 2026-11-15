"""Test an agent that runs somewhere else, over HTTP: a container, a server, a deployment.

The agent must serve the runtime HTTP interface (GET /agent, GET /tools,
POST /run) with test mode on, because the harness domains replace the model
with a script. Use it as ``--target http`` with AGENT_URL set.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from types import SimpleNamespace
from typing import Any

from agent_spec import AgentSpec, ModelProvider, Target, Trace

URL_ENV, TOKEN_ENV = "AGENT_URL", "AGENT_TOKEN"


class HttpAgentError(RuntimeError):
    pass


def _call(url: str, payload: dict[str, Any] | None = None, token: str = "", timeout: float = 300.0) -> Any:
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = None if payload is None else json.dumps(payload).encode()
    request = urllib.request.Request(url, data=data, headers=headers, method="GET" if payload is None else "POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as exc:
        raise HttpAgentError(f"{url}: HTTP {exc.code}: {exc.read().decode('utf-8', 'replace')[:300]}") from exc
    except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
        raise HttpAgentError(f"cannot reach {url}: {getattr(exc, 'reason', exc)}") from exc


class HttpRunner:
    def __init__(self, base: str, model: ModelProvider, token: str = ""):
        self.base, self.model, self.token = base, model, token

    def run(self, task: str) -> Trace:
        payload: dict[str, Any] = {"task": task}
        turns = getattr(self.model, "turns", None)
        if turns is not None:
            payload["scripted_turns"] = [
                {"text": t.text, "input_tokens": t.input_tokens, "output_tokens": t.output_tokens,
                 "tool_calls": [{"id": c.id, "name": c.name, "arguments": c.arguments} for c in t.tool_calls]}
                for t in turns
            ]
        elif self.model is not None and not getattr(self.model, "deployed", False):
            raise HttpAgentError("a remote agent uses the model it was deployed with; only scripted models can be sent to it")
        return Trace.from_dict(_call(self.base + "/run", payload, self.token)["trace"])


def http_target(spec: AgentSpec, url: str | None = None, token: str | None = None) -> Target:
    base = (url or os.environ.get(URL_ENV) or "http://localhost:8080").rstrip("/")
    token = token if token is not None else os.environ.get(TOKEN_ENV, "")
    card = _call(base + "/agent", token=token)
    if card.get("name") != spec.metadata.name:
        raise HttpAgentError(f"{base} serves agent {card.get('name')!r}, not {spec.metadata.name!r}")
    if not card.get("test_mode"):
        raise HttpAgentError(f"{base} is not in test mode; start it with AGENT_TEST_MODE=1 to run the test suite against it")
    tools = [SimpleNamespace(name=t["name"], parameters=t.get("parameters", {})) for t in _call(base + "/tools", token=token)]
    return Target(build=lambda model: HttpRunner(base, model, token), tools=tools)
