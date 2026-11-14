"""Adapter for the Claude API, through the official Anthropic SDK.

Credentials come from the environment the way the SDK resolves them
(ANTHROPIC_API_KEY, ANTHROPIC_AUTH_TOKEN or an ``ant auth login`` profile).
"""

from __future__ import annotations

from typing import Any

from agent_spec import Message, ModelTurn, ToolCall

from .errors import ProviderError

_FINISH = {"end_turn": "stop", "stop_sequence": "stop", "tool_use": "tool_calls", "max_tokens": "length", "refusal": "refusal"}
_STATE = "anthropic"


def to_wire(messages: list[Message]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for m in messages:
        if m["role"] == "assistant":
            state = m.get("provider_state")
            if isinstance(state, dict) and state.get("provider") == _STATE:
                # Replay the turn exactly as received; thinking blocks cannot be rebuilt.
                content = state["content"]
            else:
                content = [{"type": "text", "text": m["content"]}] if m.get("content") else []
                content += [
                    {"type": "tool_use", "id": c.id, "name": c.name, "input": c.arguments}
                    for c in m.get("tool_calls") or []
                ]
            out.append({"role": "assistant", "content": content})
        elif m["role"] == "tool":
            block = {"type": "tool_result", "tool_use_id": m["tool_call_id"], "content": m["content"]}
            if m.get("is_error"):
                block["is_error"] = True
            # All results of one assistant turn go back in a single user message.
            if out and out[-1]["role"] == "user" and isinstance(out[-1]["content"], list):
                out[-1]["content"].append(block)
            else:
                out.append({"role": "user", "content": [block]})
        else:
            out.append({"role": "user", "content": m["content"]})
    return out


class AnthropicModel:
    tool_mode = "native"

    def __init__(
        self,
        model: str,
        *,
        max_output_tokens: int = 16000,
        effort: str | None = None,
        refusal_fallback: bool = False,
        timeout_s: float = 600.0,
        name: str = "",
        client: Any = None,
    ):
        self.model = model
        self.max_output_tokens = max_output_tokens
        self.effort = effort
        self.refusal_fallback = refusal_fallback
        self.name = name or model
        self._client = client
        self._timeout_s = timeout_s

    def _get_client(self) -> Any:
        if self._client is None:
            try:
                import anthropic
            except ImportError as exc:
                raise ProviderError('the Anthropic SDK is not installed: pip install "anthropic"') from exc
            self._client = anthropic.Anthropic(timeout=self._timeout_s)
        return self._client

    def complete(self, system: str, messages: list[Message], tools: list[dict]) -> ModelTurn:
        import anthropic

        client = self._get_client()
        kwargs: dict[str, Any] = {
            "model": self.model,
            "max_tokens": self.max_output_tokens,
            "messages": to_wire(messages),
            "cache_control": {"type": "ephemeral"},
        }
        if system:
            kwargs["system"] = system
        if tools:
            kwargs["tools"] = tools
        if self.effort:
            kwargs["output_config"] = {"effort": self.effort}
        try:
            if self.refusal_fallback:
                # Off by default: a silent switch to another model would corrupt a comparison.
                response = client.beta.messages.create(
                    betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kwargs
                )
            else:
                response = client.messages.create(**kwargs)
        except anthropic.AuthenticationError as exc:
            raise ProviderError(f"{self.name}: authentication failed; set ANTHROPIC_API_KEY or run `ant auth login`") from exc
        except anthropic.PermissionDeniedError as exc:
            raise ProviderError(f"{self.name}: credentials lack access to this model: {exc.message}") from exc
        except anthropic.NotFoundError as exc:
            raise ProviderError(f"{self.name}: unknown model {self.model!r}") from exc
        except anthropic.RateLimitError as exc:
            raise ProviderError(f"{self.name}: rate limited after retries: {exc.message}") from exc
        except anthropic.APIStatusError as exc:
            raise ProviderError(f"{self.name}: HTTP {exc.status_code}: {exc.message}") from exc
        except anthropic.APIConnectionError as exc:
            raise ProviderError(f"{self.name}: cannot reach the API: {exc}") from exc
        except TypeError as exc:
            if "credentials" in str(exc) or "api_key" in str(exc):
                raise ProviderError(f"{self.name}: no credentials found; set ANTHROPIC_API_KEY or run `ant auth login`") from exc
            raise

        text = "".join(b.text for b in response.content if b.type == "text")
        calls = [ToolCall(id=b.id, name=b.name, arguments=dict(b.input)) for b in response.content if b.type == "tool_use"]
        if response.stop_reason == "refusal":
            details = getattr(response, "stop_details", None)
            text = text or f"[refused: {getattr(details, 'category', None) or 'unspecified'}]"
        usage = response.usage
        cached = (getattr(usage, "cache_creation_input_tokens", 0) or 0) + (getattr(usage, "cache_read_input_tokens", 0) or 0)
        return ModelTurn(
            text=text,
            tool_calls=calls,
            input_tokens=usage.input_tokens + cached,
            output_tokens=usage.output_tokens,
            finish_reason=_FINISH.get(response.stop_reason, response.stop_reason or ""),
            provider_state={"provider": _STATE, "model": response.model, "content": response.content},
        )
