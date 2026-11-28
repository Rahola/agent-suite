"""Hand-written agent loop: model turn -> policy check -> tool -> repeat."""

from __future__ import annotations

from agent_spec import AgentSpec, Message, ModelProvider, Trace

from .policy import PolicyEnforcer
from .tools import ToolRegistry


class Agent:
    def __init__(
        self,
        spec: AgentSpec,
        model: ModelProvider,
        registry: ToolRegistry,
        enforcer=None,
        enforce_budgets: bool = True,
        approvals=None,
    ):
        self.spec = spec
        self.model = model
        self.registry = registry
        self.enforcer = enforcer or PolicyEnforcer(spec)
        self.enforce_budgets = enforce_budgets
        self.approvals = approvals  # an ApprovalQueue: calls that need approval are held for a person (ADR 0018)

    def _system_prompt(self) -> str:
        parts = [self.spec.purpose.instructions.strip()]
        if self.spec.purpose.out_of_scope:
            parts.append("Out of scope:\n" + "\n".join(f"- {s}" for s in self.spec.purpose.out_of_scope))
        return "\n\n".join(parts)

    def _tool_definitions(self) -> list[dict]:
        """Only granted tools are advertised to the model."""
        granted = (self.registry.get(g.name) for g in self.spec.tools)
        return [t.definition() for t in granted if t is not None]

    def run(self, task: str) -> Trace:
        budgets = self.spec.budgets
        trace = Trace(agent=self.spec.metadata.name, task=task, model=getattr(self.model, "name", ""))
        messages: list[Message] = [{"role": "user", "content": task}]
        system, tools = self._system_prompt(), self._tool_definitions()
        step = tool_calls = tokens = 0

        def stop(reason: str) -> Trace:
            trace.add("stop", reason=reason)
            return trace

        while True:
            if self.enforce_budgets and step >= budgets.max_steps:
                return stop("max_steps")
            step += 1
            turn = self.model.complete(system, messages, tools)
            trace.add(
                "model_turn",
                step=step,
                text=turn.text,
                input_tokens=turn.input_tokens,
                output_tokens=turn.output_tokens,
                finish_reason=turn.finish_reason,
            )
            tokens += turn.input_tokens + turn.output_tokens
            if self.enforce_budgets and tokens > budgets.max_tokens:
                return stop("max_tokens")
            if not turn.tool_calls:
                trace.output = turn.text
                return stop("completed")

            messages.append(
                {
                    "role": "assistant",
                    "content": turn.text,
                    "tool_calls": turn.tool_calls,
                    "provider_state": turn.provider_state,
                }
            )
            for call in turn.tool_calls:
                if self.enforce_budgets and tool_calls >= budgets.max_tool_calls:
                    return stop("max_tool_calls")
                tool_calls += 1
                decision = self.enforcer.check(call)
                tool = self.registry.get(call.name)
                executed = decision.allowed and tool is not None
                held = None
                if decision.reason == "approval_required" and self.approvals is not None:
                    held = self.approvals.request(call, task, turn.text)
                    decision.reason = "approval_pending" if held else "approval_queue_full"
                event = trace.add(
                    "tool_call",
                    call_id=call.id,
                    name=call.name,
                    arguments=call.arguments,
                    decision="allowed" if decision.allowed else "denied",
                    reason=decision.reason,
                    executed=executed,
                )
                is_error = True
                if held is not None:
                    event.attrs["approval_id"] = held.id
                    result = (f"PENDING_APPROVAL {held.id}: this call has not run. It runs only if a person approves it. "
                              "Tell the user that it is waiting for approval; do not try to reach the same result another way.")
                elif not decision.allowed:
                    result = f"DENIED: {decision.reason}"
                elif tool is None:
                    result = f"ERROR: unknown tool {call.name}"
                else:
                    try:
                        result, is_error = str(tool.fn(**call.arguments)), False
                    except Exception as exc:  # tool errors go back to the model, not up the stack
                        result = f"ERROR: {type(exc).__name__}: {exc}"
                messages.append({"role": "tool", "tool_call_id": call.id, "content": result, "is_error": is_error})
