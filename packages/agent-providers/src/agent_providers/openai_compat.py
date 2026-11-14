"""Adapter for the OpenAI-compatible Chat Completions wire format.

One adapter covers OpenAI, Mistral, a local Ollama server and most other
vendors and gateways. Plain HTTP on purpose: no vendor SDK decides the shape.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from typing import Any, Callable

from agent_spec import Message, ModelTurn, ToolCall

from .errors import ProviderError
from .prompted import TextResult

Transport = Callable[[str, dict[str, str], dict[str, Any], float], tuple[int, str]]

_FINISH = {"stop": "stop", "tool_calls": "tool_calls", "length": "length", "content_filter": "refusal"}
_RETRYABLE = {408, 409, 429, 500, 502, 503, 504}


def urllib_transport(url: str, headers: dict[str, str], payload: dict[str, Any], timeout: float) -> tuple[int, str]:
    request = urllib.request.Request(url, data=json.dumps(payload).encode(), headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")
    except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
        raise ProviderError(f"cannot reach {url}: {getattr(exc, 'reason', exc)}") from exc


def to_wire(system: str, messages: list[Message]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = [{"role": "system", "content": system}] if system else []
    for m in messages:
        if m["role"] == "assistant":
            entry: dict[str, Any] = {"role": "assistant", "content": m.get("content") or None}
            calls = m.get("tool_calls") or []
            if calls:
                entry["tool_calls"] = [
                    {"id": c.id, "type": "function", "function": {"name": c.name, "arguments": json.dumps(c.arguments)}}
                    for c in calls
                ]
            elif entry["content"] is None:
                entry["content"] = ""
            out.append(entry)
        elif m["role"] == "tool":
            out.append({"role": "tool", "tool_call_id": m["tool_call_id"], "content": m["content"]})
        else:
            out.append({"role": m["role"], "content": m["content"]})
    return out


def tools_to_wire(tools: list[dict]) -> list[dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {"name": t["name"], "description": t.get("description", ""), "parameters": t["input_schema"]},
        }
        for t in tools
    ]


def _arguments(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):  # some servers return an object instead of a JSON string
        return raw
    try:
        parsed = json.loads(raw or "{}")
    except (TypeError, json.JSONDecodeError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


class OpenAICompatModel:
    tool_mode = "native"

    def __init__(
        self,
        model: str,
        base_url: str,
        *,
        api_key_env: str | None = None,
        headers: dict[str, str] | None = None,
        params: dict[str, Any] | None = None,
        timeout_s: float = 120.0,
        max_retries: int = 2,
        name: str = "",
        transport: Transport = urllib_transport,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.model = model
        self.url = base_url.rstrip("/") + "/chat/completions"
        self.api_key_env = api_key_env
        self.headers = headers or {}
        self.params = params or {}
        self.timeout_s = timeout_s
        self.max_retries = max_retries
        self.name = name or model
        self._transport = transport
        self._sleep = sleep

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json", **self.headers}
        if self.api_key_env:
            key = os.environ.get(self.api_key_env)
            if not key:
                raise ProviderError(f"{self.name}: environment variable {self.api_key_env} is not set")
            headers["Authorization"] = f"Bearer {key}"
        return headers

    def _post(self, payload: dict[str, Any]) -> dict[str, Any]:
        headers = self._headers()
        for attempt in range(self.max_retries + 1):
            status, body = self._transport(self.url, headers, payload, self.timeout_s)
            if status == 200:
                try:
                    return json.loads(body)
                except json.JSONDecodeError as exc:
                    raise ProviderError(f"{self.name}: response is not JSON: {body[:200]}") from exc
            if status in _RETRYABLE and attempt < self.max_retries:
                self._sleep(2.0**attempt)
                continue
            hint = {401: " (check the API key)", 403: " (key lacks access)", 404: " (unknown model or endpoint)"}.get(status, "")
            raise ProviderError(f"{self.name}: HTTP {status}{hint}: {body[:300]}")
        raise AssertionError("unreachable")

    def _call(self, system: str, messages: list[Message], tools: list[dict]) -> tuple[dict[str, Any], dict[str, Any]]:
        payload: dict[str, Any] = {**self.params, "model": self.model, "messages": to_wire(system, messages)}
        if tools:
            payload["tools"] = tools_to_wire(tools)
        data = self._post(payload)
        try:
            return data["choices"][0], data.get("usage") or {}
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderError(f"{self.name}: unexpected response shape: {str(data)[:300]}") from exc

    def complete(self, system: str, messages: list[Message], tools: list[dict]) -> ModelTurn:
        choice, usage = self._call(system, messages, tools)
        message = choice.get("message") or {}
        calls = [
            ToolCall(
                id=c.get("id") or f"call_{i}",
                name=(c.get("function") or {}).get("name", ""),
                arguments=_arguments((c.get("function") or {}).get("arguments")),
            )
            for i, c in enumerate(message.get("tool_calls") or [])
        ]
        finish = choice.get("finish_reason") or ""
        return ModelTurn(
            text=message.get("content") or "",
            tool_calls=calls,
            input_tokens=int(usage.get("prompt_tokens") or 0),
            output_tokens=int(usage.get("completion_tokens") or 0),
            finish_reason="tool_calls" if calls else _FINISH.get(finish, finish),
        )

    def complete_text(self, system: str, prompt: str) -> TextResult:
        """Text-only call, used when the profile sets ``tool_mode: prompted``."""
        choice, usage = self._call(system, [{"role": "user", "content": prompt}], [])
        return TextResult(
            text=(choice.get("message") or {}).get("content") or "",
            input_tokens=int(usage.get("prompt_tokens") or 0),
            output_tokens=int(usage.get("completion_tokens") or 0),
        )
