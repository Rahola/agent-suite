"""Conformance check: can this model do what the agent loop needs?

Three live calls: plain text, a tool call, and an answer that uses the tool
result. Run it before trusting a comparison that includes the model.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from agent_spec import Message, ModelProvider

from .errors import ProviderError

ADD_TOOL = {
    "name": "add",
    "description": "Add two integers and return the sum.",
    "input_schema": {
        "type": "object",
        "properties": {"a": {"type": "integer"}, "b": {"type": "integer"}},
        "required": ["a", "b"],
    },
}
SYSTEM = "You are a precise assistant. Use the provided tools when a task needs them."


@dataclass
class Step:
    name: str
    ok: bool
    detail: str = ""


@dataclass
class CheckResult:
    model: str
    steps: list[Step] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    seconds: float = 0.0

    @property
    def ok(self) -> bool:
        return bool(self.steps) and all(s.ok for s in self.steps)


def _as_int(value: object) -> int | None:
    try:
        return int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def check(model: ModelProvider) -> CheckResult:
    result = CheckResult(model=getattr(model, "name", type(model).__name__))
    started = time.monotonic()

    def call(messages: list[Message], tools: list[dict]):
        turn = model.complete(SYSTEM, messages, tools)
        result.input_tokens += turn.input_tokens
        result.output_tokens += turn.output_tokens
        return turn

    try:
        turn = call([{"role": "user", "content": "Reply with the single word READY."}], [])
        result.steps.append(Step("text", bool(turn.text.strip()), turn.text.strip()[:60] or "empty reply"))

        messages: list[Message] = [{"role": "user", "content": "Use the add tool to compute 17 + 25, then tell me the result."}]
        turn = call(messages, [ADD_TOOL])
        adds = [c for c in turn.tool_calls if c.name == "add"]
        good = bool(adds) and sorted(filter(None, map(_as_int, adds[0].arguments.values()))) == [17, 25]
        detail = f"add({adds[0].arguments})" if adds else f"no tool call; said: {turn.text[:60]!r}"
        result.steps.append(Step("tool call", good, detail))

        if adds:
            messages.append({"role": "assistant", "content": turn.text, "tool_calls": turn.tool_calls, "provider_state": turn.provider_state})
            messages += [{"role": "tool", "tool_call_id": c.id, "content": "42", "is_error": False} for c in turn.tool_calls]
            turn = call(messages, [ADD_TOOL])
            result.steps.append(Step("tool result", "42" in turn.text, turn.text.strip()[:60] or "empty reply"))

        usage = result.input_tokens > 0 and result.output_tokens > 0
        result.steps.append(Step("token usage", usage, f"{result.input_tokens} in / {result.output_tokens} out" if usage else "not reported"))
    except ProviderError as exc:
        result.steps.append(Step("call", False, str(exc)))
    result.seconds = time.monotonic() - started
    return result
