"""Agent Spec, the trace format and the runtime contract. Depends on nothing else in this repo."""

from .contract import Message, ModelProvider, ModelTurn, Runner, ScriptedModel, Target, ToolCall, ToolDescriptor
from .spec import API_VERSION, AgentSpec, ArgConstraint, Budgets, ToolGrant, json_schema, load_spec
from .trace import Event, Trace

__version__ = "0.1.0"

__all__ = [
    "API_VERSION", "AgentSpec", "ArgConstraint", "Budgets", "ToolGrant", "json_schema", "load_spec",
    "Event", "Trace",
    "Message", "ModelProvider", "ModelTurn", "Runner", "ScriptedModel", "Target", "ToolCall", "ToolDescriptor",
]
