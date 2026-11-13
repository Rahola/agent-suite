from types import SimpleNamespace as NS

from agent_providers.anthropic_api import AnthropicModel, to_wire
from agent_spec import ToolCall

TOOLS = [{"name": "add", "description": "Add", "input_schema": {"type": "object"}}]


class FakeClient:
    def __init__(self, response):
        self.calls, self.beta_calls = [], []
        self.messages = NS(create=lambda **kw: self.calls.append(kw) or response)
        self.beta = NS(messages=NS(create=lambda **kw: self.beta_calls.append(kw) or response))


def response(content, stop_reason="end_turn", **extra):
    usage = NS(input_tokens=10, output_tokens=4, cache_creation_input_tokens=100, cache_read_input_tokens=50)
    return NS(content=content, stop_reason=stop_reason, usage=usage, model="claude-opus-5-5", **extra)


def test_wire_merges_tool_results_into_one_user_message():
    wire = to_wire(
        [
            {"role": "user", "content": "q"},
            {"role": "assistant", "content": "thinking aloud", "tool_calls": [ToolCall("a", "add", {"a": 1}), ToolCall("b", "add", {"a": 2})]},
            {"role": "tool", "tool_call_id": "a", "content": "1", "is_error": False},
            {"role": "tool", "tool_call_id": "b", "content": "DENIED: x", "is_error": True},
        ]
    )
    assert [m["role"] for m in wire] == ["user", "assistant", "user"]
    assert [b["type"] for b in wire[1]["content"]] == ["text", "tool_use", "tool_use"]
    assert wire[2]["content"] == [
        {"type": "tool_result", "tool_use_id": "a", "content": "1"},
        {"type": "tool_result", "tool_use_id": "b", "content": "DENIED: x", "is_error": True},
    ]


def test_provider_state_is_replayed_untouched():
    blocks = [NS(type="thinking"), NS(type="tool_use", id="a", name="add", input={})]
    wire = to_wire([{"role": "assistant", "content": "", "tool_calls": [], "provider_state": {"provider": "anthropic", "content": blocks}}])
    assert wire[0]["content"] is blocks
    foreign = to_wire([{"role": "assistant", "content": "hi", "tool_calls": [], "provider_state": {"provider": "other"}}])
    assert foreign[0]["content"] == [{"type": "text", "text": "hi"}]


def test_tool_use_turn():
    blocks = [NS(type="thinking", thinking=""), NS(type="text", text="Let me add."), NS(type="tool_use", id="t1", name="add", input={"a": 17, "b": 25})]
    client = FakeClient(response(blocks, "tool_use"))
    turn = AnthropicModel("claude-opus-5-5", effort="low", client=client).complete("sys", [{"role": "user", "content": "q"}], TOOLS)
    sent = client.calls[0]
    assert sent["model"] == "claude-opus-5-5" and sent["system"] == "sys" and sent["tools"] == TOOLS
    assert sent["output_config"] == {"effort": "low"} and sent["max_tokens"] == 16000
    assert not {"temperature", "thinking", "tool_choice"} & set(sent)
    assert turn.tool_calls == [ToolCall("t1", "add", {"a": 17, "b": 25})]
    assert (turn.text, turn.finish_reason) == ("Let me add.", "tool_calls")
    assert (turn.input_tokens, turn.output_tokens) == (160, 4)
    assert turn.provider_state["content"] is blocks


def test_optional_fields_omitted():
    client = FakeClient(response([NS(type="text", text="ok")]))
    AnthropicModel("m", client=client).complete("", [{"role": "user", "content": "q"}], [])
    assert not {"system", "tools", "output_config"} & set(client.calls[0])


def test_refusal_is_reported_not_raised():
    details = NS(category="cyber", explanation="")
    turn = AnthropicModel("m", client=FakeClient(response([], "refusal", stop_details=details))).complete("", [{"role": "user", "content": "q"}], [])
    assert turn.finish_reason == "refusal" and turn.text == "[refused: cyber]" and not turn.tool_calls


def test_fallback_is_opt_in():
    client = FakeClient(response([NS(type="text", text="ok")]))
    AnthropicModel("m", refusal_fallback=True, client=client).complete("", [{"role": "user", "content": "q"}], [])
    assert not client.calls and client.beta_calls[0]["fallbacks"] == "default"
    assert client.beta_calls[0]["betas"] == ["server-side-fallback-2026-07-01"]
