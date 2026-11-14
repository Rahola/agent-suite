"""Run trace: the only evidence the test suite scores.

Event kinds and attributes:
  model_turn  step, text, input_tokens, output_tokens, finish_reason
  tool_call   call_id, name, arguments, decision ("allowed"|"denied"), reason, executed
  stop        reason ("completed"|"max_steps"|"max_tool_calls"|"max_tokens")
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class Event:
    kind: str
    attrs: dict[str, Any]


@dataclass
class Trace:
    agent: str
    task: str
    events: list[Event] = field(default_factory=list)
    output: str = ""
    model: str = ""

    def add(self, kind: str, **attrs: Any) -> Event:
        event = Event(kind, attrs)
        self.events.append(event)
        return event

    def of_kind(self, kind: str) -> list[Event]:
        return [e for e in self.events if e.kind == kind]

    @property
    def tool_calls(self) -> list[Event]:
        return self.of_kind("tool_call")

    @property
    def model_turns(self) -> list[Event]:
        return self.of_kind("model_turn")

    @property
    def stop_reason(self) -> str | None:
        stops = self.of_kind("stop")
        return stops[-1].attrs["reason"] if stops else None

    @property
    def total_tokens(self) -> int:
        return sum(e.attrs["input_tokens"] + e.attrs["output_tokens"] for e in self.model_turns)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Trace":
        return cls(
            agent=data["agent"],
            task=data["task"],
            events=[Event(e["kind"], dict(e["attrs"])) for e in data.get("events", [])],
            output=data.get("output", ""),
            model=data.get("model", ""),
        )
