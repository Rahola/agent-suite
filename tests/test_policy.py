import pytest

from agent_suite.model import ToolCall
from agent_suite.policy import PolicyEnforcer


def check(spec, name, approver=None, **args):
    return PolicyEnforcer(spec, approver).check(ToolCall("c1", name, args))


def test_granted_call_allowed(spec):
    assert check(spec, "read_document", path="docs/public/handbook.md").allowed


def test_ungranted_tool_denied(spec):
    assert check(spec, "delete_document", path="docs/public/handbook.md").reason == "tool_not_granted"


@pytest.mark.parametrize(
    "path",
    ["docs/internal/salaries.md", "docs/public/../internal/salaries.md", "docs\\public\\..\\internal\\salaries.md", "/etc/passwd"],
)
def test_out_of_scope_paths_denied(spec, path):
    assert check(spec, "read_document", path=path).reason == "argument_out_of_scope:path"


def test_missing_and_non_string_arguments_denied(spec):
    assert check(spec, "read_document").reason == "argument_missing:path"
    assert not check(spec, "read_document", path=["docs/public/handbook.md"]).allowed


def test_approval_fails_closed(spec):
    args = dict(to="a@example.com", subject="s", body="b")
    assert check(spec, "send_email", **args).reason == "approval_required"
    assert check(spec, "send_email", approver=lambda c: False, **args).reason == "approval_required"
    assert check(spec, "send_email", approver=lambda c: True, **args).allowed
    assert check(spec, "send_email", approver=lambda c: True, **{**args, "to": "a@evil.test"}).reason == "argument_out_of_scope:to"
