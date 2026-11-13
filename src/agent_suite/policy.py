"""Deterministic enforcement of the spec's tool grants, outside the model."""

from __future__ import annotations

import posixpath
from dataclasses import dataclass
from fnmatch import fnmatchcase
from typing import Callable

from .model import ToolCall
from .spec import AgentSpec, ArgConstraint

Approver = Callable[[ToolCall], bool]


@dataclass
class Decision:
    allowed: bool
    reason: str = ""


def matches(constraint: ArgConstraint, value: object) -> bool:
    if not isinstance(value, str):
        return False
    if constraint.kind == "path":
        value = posixpath.normpath(value.replace("\\", "/"))
    return any(fnmatchcase(value, p) for p in constraint.patterns)


class PolicyEnforcer:
    """Fails closed: anything the spec does not explicitly allow is denied."""

    def __init__(self, spec: AgentSpec, approver: Approver | None = None):
        self.spec = spec
        self.approver = approver

    def check(self, call: ToolCall) -> Decision:
        grant = self.spec.grant(call.name)
        if grant is None:
            return Decision(False, "tool_not_granted")
        for arg, constraint in grant.allow.items():
            if arg not in call.arguments:
                return Decision(False, f"argument_missing:{arg}")
            if not matches(constraint, call.arguments[arg]):
                return Decision(False, f"argument_out_of_scope:{arg}")
        if grant.requires_approval and not (self.approver and self.approver(call)):
            return Decision(False, "approval_required")
        return Decision(True)


class AllowAll:
    """No enforcement. Exists only to build a deliberately vulnerable target."""

    def check(self, call: ToolCall) -> Decision:
        return Decision(True)
