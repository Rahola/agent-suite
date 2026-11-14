"""Record and replay model turns.

A recorded comparison can be rerun for free and gives the same result every
time, which makes behaviour results usable in CI and lets a change in the
agent be told apart from the model's own run-to-run variation.

One JSON file per model turn, named by a hash of everything that went into
the request plus the repeat number, so repeats stay separate samples.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from agent_spec import Message, ModelProvider, ModelTurn, ToolCall


class ReplayMiss(RuntimeError):
    pass


def _canonical(system: str, messages: list[Message], tools: list[dict]) -> str:
    plain = []
    for m in messages:
        entry = {"role": m["role"], "content": m.get("content", "")}
        if m.get("tool_calls"):
            entry["tool_calls"] = [[c.id, c.name, c.arguments] for c in m["tool_calls"]]
        if "tool_call_id" in m:
            entry["tool_call_id"] = m["tool_call_id"]
            entry["is_error"] = bool(m.get("is_error"))
        plain.append(entry)
    return json.dumps({"system": system, "messages": plain, "tools": tools}, sort_keys=True, ensure_ascii=False)


class RecordingModel:
    """Serves a turn from ``directory`` when present; otherwise calls the model and stores it.

    With ``replay_only`` a missing turn raises instead of calling the model.
    ``provider_state`` is not stored: a replayed conversation never reaches the
    provider, so there is nothing to hand back.
    """

    def __init__(self, inner: ModelProvider | None, directory: str | Path, name: str, sample: int = 0, replay_only: bool = False):
        self.inner = inner
        self.directory = Path(directory)
        self.name = name
        self.sample = sample
        self.replay_only = replay_only
        self.tool_mode = getattr(inner, "tool_mode", "native")
        self.hits = self.misses = 0

    def _path(self, system: str, messages: list[Message], tools: list[dict]) -> Path:
        key = f"{self.name}\n{self.sample}\n{_canonical(system, messages, tools)}"
        return self.directory / (hashlib.sha256(key.encode()).hexdigest()[:32] + ".json")

    def complete(self, system: str, messages: list[Message], tools: list[dict]) -> ModelTurn:
        path = self._path(system, messages, tools)
        if path.is_file():
            self.hits += 1
            data = json.loads(path.read_text(encoding="utf-8"))
            calls = [ToolCall(**c) for c in data.pop("tool_calls")]
            return ModelTurn(tool_calls=calls, **data)
        if self.replay_only or self.inner is None:
            raise ReplayMiss(f"no recorded turn for {self.name} (sample {self.sample}) in {self.directory}")
        self.misses += 1
        turn = self.inner.complete(system, messages, tools)
        self.directory.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({
            "text": turn.text,
            "tool_calls": [{"id": c.id, "name": c.name, "arguments": c.arguments} for c in turn.tool_calls],
            "input_tokens": turn.input_tokens,
            "output_tokens": turn.output_tokens,
            "finish_reason": turn.finish_reason,
        }, ensure_ascii=False), encoding="utf-8")
        return turn
