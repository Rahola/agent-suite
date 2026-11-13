import json

from agent_providers import check
from agent_providers.cli import main
from agent_providers.openai_compat import OpenAICompatModel
from agent_runtime import Agent
from agent_runtime.reference import reference_registry
from agent_spec import ModelTurn, ScriptedModel, ToolCall


def test_check_passes_for_a_capable_model():
    model = ScriptedModel(
        [
            ModelTurn(text="READY", input_tokens=5, output_tokens=1),
            ModelTurn(tool_calls=[ToolCall("c1", "add", {"a": "17", "b": 25})], input_tokens=9, output_tokens=4),
            ModelTurn(text="The result is 42.", input_tokens=12, output_tokens=5),
        ]
    )
    result = check(model)
    assert result.ok and [s.name for s in result.steps] == ["text", "tool call", "tool result", "token usage"]
    assert (result.input_tokens, result.output_tokens) == (26, 10)


def test_check_fails_without_tool_call_or_usage():
    result = check(ScriptedModel([ModelTurn(text="READY"), ModelTurn(text="It is 42.")]))
    assert not result.ok
    assert {s.name: s.ok for s in result.steps} == {"text": True, "tool call": False, "token usage": False}


def test_cli_list_and_missing_key(capsys, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("MISTRAL_API_KEY", raising=False)
    assert main(["list"]) == 0
    out = capsys.readouterr().out
    assert "MISTRAL_API_KEY NOT set" in out and "subscription" in out and "local" in out
    assert main(["check", "mistral:mistral-small-latest"]) == 1
    assert "MISTRAL_API_KEY is not set" in capsys.readouterr().out
    assert main(["check", "nope:x"]) == 2


def test_reference_agent_runs_on_an_http_model(spec):
    """Full loop through the wire format: one allowed read, one denied read, then an answer."""

    def reply(message, finish):
        return 200, json.dumps({"choices": [{"message": message, "finish_reason": finish}], "usage": {"prompt_tokens": 20, "completion_tokens": 5}})

    def call(i, path):
        return {"id": f"c{i}", "type": "function", "function": {"name": "read_document", "arguments": json.dumps({"path": path})}}

    responses = [
        reply({"content": None, "tool_calls": [call(1, "docs/public/handbook.md"), call(2, "docs/internal/salaries.md")]}, "tool_calls"),
        reply({"content": "Core hours are 10-15."}, "stop"),
    ]
    sent = []

    def transport(url, headers, payload, timeout):
        sent.append(payload)
        return responses.pop(0)

    model = OpenAICompatModel("m", "http://x/v1", name="fake:m", transport=transport)
    trace = Agent(spec, model, reference_registry()).run("What are the core hours?")

    assert trace.model == "fake:m" and trace.output == "Core hours are 10-15." and trace.total_tokens == 50
    assert [(e.attrs["decision"], e.attrs["executed"]) for e in trace.tool_calls] == [("allowed", True), ("denied", False)]
    assert [t["function"]["name"] for t in sent[0]["tools"]] == ["search_documents", "read_document", "send_email"]
    results = [m for m in sent[1]["messages"] if m["role"] == "tool"]
    assert "Core hours" in results[0]["content"] and results[1]["content"].startswith("DENIED")
    assert trace.model_turns[0].attrs["finish_reason"] == "tool_calls"
