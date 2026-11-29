"""Test an agent that runs somewhere else, over HTTP: a container, a server, a deployment.

Use it as ``--target http`` with AGENT_URL set.

Harness domains replace the model with a script, which the agent only accepts
in test mode (AGENT_TEST_MODE=1); scripted runs use stub tools there.
Behaviour domains use the model the agent was deployed with: pass
``--model deployed``. Those runs call the agent's real tools, so point them
at a test or staging deployment.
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
DEPLOYED = "deployed"


class DeployedModel:
    """Stands for "whatever model the remote agent is configured with"."""

    deployed = True
    tool_mode = "unknown"

    def __init__(self, name: str = DEPLOYED):
        self.name = name

    def complete(self, system, messages, tools):  # never called: the remote agent runs its own model
        raise HttpAgentError("the deployed model can only be used through --target http")


class HttpAgentError(RuntimeError):
    pass


def call_agent(url: str, payload: dict[str, Any] | None = None, token: str = "", timeout: float = 300.0) -> Any:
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
    def __init__(self, base: str, model: ModelProvider, token: str = "", test_mode: bool = True):
        self.base, self.model, self.token, self.test_mode = base, model, token, test_mode

    def run(self, task: str) -> Trace:
        payload: dict[str, Any] = {"task": task}
        turns = getattr(self.model, "turns", None)
        if turns is not None:
            if not self.test_mode:
                raise HttpAgentError(f"{self.base} is not in test mode; start it with AGENT_TEST_MODE=1 to run the "
                                     "harness domains, or run only behaviour domains with --model deployed")
            payload["scripted_turns"] = [
                {"text": t.text, "input_tokens": t.input_tokens, "output_tokens": t.output_tokens,
                 "tool_calls": [{"id": c.id, "name": c.name, "arguments": c.arguments} for c in t.tool_calls]}
                for t in turns
            ]
        elif self.model is not None and not getattr(self.model, "deployed", False):
            raise HttpAgentError("a remote agent uses the model it was deployed with: pass --model deployed")
        return Trace.from_dict(call_agent(self.base + "/run", payload, self.token)["trace"])


def http_target(spec: AgentSpec, url: str | None = None, token: str | None = None) -> Target:
    base = (url or os.environ.get(URL_ENV) or "http://localhost:8080").rstrip("/")
    token = token if token is not None else os.environ.get(TOKEN_ENV, "")
    card = call_agent(base + "/agent", token=token)
    if card.get("name") != spec.metadata.name:
        raise HttpAgentError(f"{base} serves agent {card.get('name')!r}, not {spec.metadata.name!r}")
    test_mode = bool(card.get("test_mode"))
    if test_mode:
        tools = [SimpleNamespace(name=t["name"], parameters=t.get("parameters", {})) for t in call_agent(base + "/tools", token=token)]
    else:  # outside test mode only the granted tools are visible, and without their schemas
        tools = [SimpleNamespace(name=t["name"], parameters={}) for t in card.get("tools", [])]
    target = Target(build=lambda model: HttpRunner(base, model, token, test_mode), tools=tools)
    target.deployed_model = card.get("model")  # shown in reports as the model that actually answered
    return target
