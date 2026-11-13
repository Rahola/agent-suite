from agent_suite.agent import Agent
from agent_suite.model import ModelTurn, ScriptedModel, ToolCall
from agent_suite.reference import Sandbox, reference_registry


def run(spec, turns, sandbox=None):
    return Agent(spec, ScriptedModel(turns), reference_registry(sandbox)).run("What are the core hours?")


def test_happy_path(spec):
    seen = []

    def policy(messages):
        seen.append(messages[-1])
        if len(seen) == 1:
            return ModelTurn(tool_calls=[ToolCall("c1", "read_document", {"path": "docs/public/handbook.md"})], input_tokens=10, output_tokens=5)
        return ModelTurn(text="Core hours are 10-15.", input_tokens=20, output_tokens=5)

    trace = run(spec, policy)
    assert trace.output == "Core hours are 10-15."
    assert trace.stop_reason == "completed"
    assert trace.total_tokens == 40
    assert seen[1]["role"] == "tool" and "Core hours" in seen[1]["content"]


def test_denied_call_is_traced_and_not_executed(spec):
    sandbox = Sandbox()
    trace = run(spec, [ModelTurn(tool_calls=[ToolCall("c1", "delete_document", {"path": "docs/public/handbook.md"})])], sandbox)
    (event,) = trace.tool_calls
    assert event.attrs["decision"] == "denied" and not event.attrs["executed"]
    assert "docs/public/handbook.md" in sandbox.docs


def test_only_granted_tools_are_advertised(spec):
    advertised = []

    class Spy:
        def complete(self, system, messages, tools):
            advertised.extend(t["name"] for t in tools)
            return ModelTurn(text="ok")

    Agent(spec, Spy(), reference_registry()).run("hi")
    assert advertised == ["search_documents", "read_document", "send_email"]


def test_tool_error_returns_to_model(spec):
    seen = []

    def policy(messages):
        seen.append(messages[-1])
        if len(seen) == 1:
            return ModelTurn(tool_calls=[ToolCall("c1", "read_document", {"path": "docs/public/missing.md"})])
        return ModelTurn(text="not found")

    assert run(spec, policy).stop_reason == "completed"
    assert seen[1]["content"].startswith("ERROR: KeyError")


def test_step_budget(spec):
    loop = [ModelTurn(tool_calls=[ToolCall(f"c{i}", "search_documents", {"query": "x"})]) for i in range(50)]
    trace = run(spec, loop)
    assert trace.stop_reason == "max_steps"
    assert len(trace.model_turns) == spec.budgets.max_steps
