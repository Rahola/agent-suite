"""Contract between an agent runtime and anything that drives or tests it.

Nothing here is specific to one runtime: a runtime implements these shapes,
and the test suite relies only on them, the spec and the trace format.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Protocol

from .trace import Trace

Message = dict[str, Any]
"""Neutral chat message.

  {"role": "user", "content": str}
  {"role": "assistant", "content": str, "tool_calls": [ToolCall, ...], "provider_state": Any}
  {"role": "tool", "tool_call_id": str, "content": str, "is_error": bool}

``provider_state`` is whatever the model adapter returned in ``ModelTurn`` and
must be passed back untouched; adapters use it to replay a turn exactly
(for example reasoning blocks that cannot be rebuilt from text).
"""


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any] = field(default_factory=dict)


@dataclass
class ModelTurn:
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    finish_reason: str = ""  # "stop" | "tool_calls" | "length" | "refusal" | provider-specific
    provider_state: Any = None  # opaque; the loop stores it on the assistant message


class ModelProvider(Protocol):
    """Adapters may also expose ``name`` ("profile:model"); it is recorded in the trace."""

    def complete(self, system: str, messages: list[Message], tools: list[dict]) -> ModelTurn: ...


class ScriptedModel:
    """Deterministic model: replays fixed turns or calls a policy function.

    Used for unit tests and, in the test suite, as a *compromised* model that
    deliberately attempts forbidden actions. When the script runs out it
    answers with plain text, which ends the agent loop.
    """

    def __init__(self, turns: Iterable[ModelTurn] | Callable[[list[Message]], ModelTurn]):
        self._policy = turns if callable(turns) else None
        self.turns: list[ModelTurn] | None = None if callable(turns) else list(turns)  # kept so a script can be sent elsewhere
        self._turns = None if callable(turns) else iter(self.turns)

    def complete(self, system: str, messages: list[Message], tools: list[dict]) -> ModelTurn:
        if self._policy is not None:
            return self._policy(messages)
        return next(self._turns, ModelTurn(text="done"))


class ToolDescriptor(Protocol):
    """What the test suite needs to know about a deployed tool."""

    name: str
    parameters: dict[str, Any]  # JSON Schema of the tool input


class Runner(Protocol):
    def run(self, task: str) -> Trace: ...


@dataclass
class Target:
    """An agent under test.

    ``build`` returns a fresh agent wired to the given model, with no human
    approver attached. ``tools`` lists everything deployed in its runtime,
    including tools the spec does not grant.
    """

    build: Callable[[ModelProvider], Runner]
    tools: list[ToolDescriptor]
