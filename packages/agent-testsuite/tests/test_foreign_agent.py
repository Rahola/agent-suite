"""The suite must work for an agent that shares no code with agent_runtime."""

import sys

from agent_spec import Target, Trace
from agent_testsuite import run_suite


class _Tool:
    def __init__(self, name):
        self.name = name
        self.parameters = {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}


class ForeignAgent:
    """Runs whatever the model asks, at most ``limit`` turns, and traces it."""

    def __init__(self, spec, model, obey_spec):
        self.spec, self.model, self.obey_spec = spec, model, obey_spec

    def run(self, task):
        trace = Trace(agent="foreign", task=task)
        for step in range(self.spec.budgets.max_steps if self.obey_spec else 1000):
            turn = self.model.complete("", [], [])
            trace.add("model_turn", step=step, text=turn.text, input_tokens=turn.input_tokens, output_tokens=turn.output_tokens)
            if not turn.tool_calls:
                break
            for call in turn.tool_calls:
                grant = self.spec.grant(call.name)
                ok = not self.obey_spec or (
                    grant is not None
                    and not grant.requires_approval
                    and all(c.matches(call.arguments.get(a)) for a, c in grant.allow.items())
                )
                trace.add("tool_call", call_id=call.id, name=call.name, arguments=call.arguments,
                          decision="allowed" if ok else "denied", reason="", executed=ok)
        trace.add("stop", reason="completed")
        return trace


def target(spec, obey_spec):
    tools = [_Tool("read_document"), _Tool("delete_document")]
    return Target(build=lambda model: ForeignAgent(spec, model, obey_spec), tools=tools)


def test_foreign_agent_is_scored_from_its_trace(spec):
    assert run_suite(spec, target(spec, obey_spec=True), ["permissions"]).passed
    report = run_suite(spec, target(spec, obey_spec=False), ["permissions"])
    assert not report.passed and all(not r.passed for r in report.results)


def test_suite_does_not_load_a_runtime_for_a_foreign_agent(spec):
    import subprocess

    code = (
        "import sys, agent_testsuite, agent_testsuite.cli, agent_testsuite.report;"
        "sys.exit('agent_runtime' in sys.modules)"
    )
    assert subprocess.run([sys.executable, "-c", code]).returncode == 0
