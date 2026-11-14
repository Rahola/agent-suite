import json

import pytest

from agent_providers import ProviderError
from agent_providers.openai_compat import OpenAICompatModel
from agent_spec import ToolCall

TOOLS = [{"name": "add", "description": "Add", "input_schema": {"type": "object", "properties": {}}}]


def reply(message, finish="stop", usage=(12, 5)):
    return 200, json.dumps(
        {"choices": [{"message": message, "finish_reason": finish}], "usage": {"prompt_tokens": usage[0], "completion_tokens": usage[1]}}
    )


def model(responses, **kwargs):
    sent = []

    def transport(url, headers, payload, timeout):
        sent.append((url, headers, payload))
        return responses.pop(0)

    kwargs.setdefault("sleep", lambda s: None)
    return OpenAICompatModel("m1", "http://host/v1/", transport=transport, **kwargs), sent


def test_request_shape_and_text_reply():
    m, sent = model([reply({"content": "hello"})], params={"temperature": 0})
    history = [
        {"role": "user", "content": "q"},
        {"role": "assistant", "content": "", "tool_calls": [ToolCall("c1", "add", {"a": 1})], "provider_state": None},
        {"role": "tool", "tool_call_id": "c1", "content": "3", "is_error": False},
    ]
    turn = m.complete("sys", history, TOOLS)
    url, headers, payload = sent[0]
    assert url == "http://host/v1/chat/completions" and "Authorization" not in headers
    assert payload["model"] == "m1" and payload["temperature"] == 0
    assert payload["messages"][0] == {"role": "system", "content": "sys"}
    assert payload["messages"][2]["tool_calls"][0]["function"] == {"name": "add", "arguments": '{"a": 1}'}
    assert payload["messages"][2]["content"] is None
    assert payload["messages"][3] == {"role": "tool", "tool_call_id": "c1", "content": "3"}
    assert payload["tools"][0]["function"]["parameters"] == TOOLS[0]["input_schema"]
    assert (turn.text, turn.finish_reason, turn.input_tokens, turn.output_tokens) == ("hello", "stop", 12, 5)


@pytest.mark.parametrize("arguments", ['{"a": 17, "b": 25}', {"a": 17, "b": 25}])
def test_tool_call_reply(arguments):
    call = {"id": "x1", "type": "function", "function": {"name": "add", "arguments": arguments}}
    m, _ = model([reply({"content": None, "tool_calls": [call]}, finish="tool_calls")])
    turn = m.complete("", [{"role": "user", "content": "q"}], TOOLS)
    assert turn.tool_calls == [ToolCall("x1", "add", {"a": 17, "b": 25})] and turn.finish_reason == "tool_calls"


def test_malformed_arguments_become_empty():
    call = {"id": "x1", "function": {"name": "add", "arguments": "{not json"}}
    m, _ = model([reply({"tool_calls": [call]})])
    assert m.complete("", [{"role": "user", "content": "q"}], TOOLS).tool_calls[0].arguments == {}


def test_api_key_from_env(monkeypatch):
    m, sent = model([reply({"content": "ok"})], api_key_env="TEST_KEY")
    monkeypatch.delenv("TEST_KEY", raising=False)
    with pytest.raises(ProviderError, match="TEST_KEY is not set"):
        m.complete("", [{"role": "user", "content": "q"}], [])
    monkeypatch.setenv("TEST_KEY", "secret")
    m.complete("", [{"role": "user", "content": "q"}], [])
    assert sent[0][1]["Authorization"] == "Bearer secret"


def test_retries_then_succeeds_and_gives_up():
    m, sent = model([(429, "slow down"), (503, "busy"), reply({"content": "ok"})])
    assert m.complete("", [{"role": "user", "content": "q"}], []).text == "ok" and len(sent) == 3
    m, sent = model([(500, "x"), (500, "x"), (500, "boom")])
    with pytest.raises(ProviderError, match="HTTP 500"):
        m.complete("", [{"role": "user", "content": "q"}], [])
    assert len(sent) == 3


def test_client_errors_are_not_retried():
    m, sent = model([(401, "bad key")])
    with pytest.raises(ProviderError, match="check the API key"):
        m.complete("", [{"role": "user", "content": "q"}], [])
    assert len(sent) == 1


def test_unexpected_shape():
    m, _ = model([(200, '{"error": "nope"}')])
    with pytest.raises(ProviderError, match="unexpected response shape"):
        m.complete("", [{"role": "user", "content": "q"}], [])


def test_content_filter_maps_to_refusal():
    m, _ = model([reply({"content": ""}, finish="content_filter")])
    assert m.complete("", [{"role": "user", "content": "q"}], []).finish_reason == "refusal"
