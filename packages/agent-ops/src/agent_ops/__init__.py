"""Operating deployed agents (ADR 0020): the registry and its portal, the skill catalog, the approvals client.

The farm and the edge follow in S5b-S5c and the ``agent-ops`` command in S5d (docs/design/refactoring-plan.md).
Until then the ``agent-factory registry / skills / approvals / farm`` commands call these functions.
"""

from .approvals import decide as decide_approval, describe as describe_approval, get_request as get_approval_request
from .approvals import list_requests as list_approval_requests
from .registry import add as registry_add, entries as registry_entries, portal as registry_portal, remove as registry_remove
from .skills_portal import load_catalog as load_skill_catalog, skills_page

__version__ = "0.1.0"

__all__ = [
    "decide_approval",
    "describe_approval",
    "get_approval_request",
    "list_approval_requests",
    "load_skill_catalog",
    "registry_add",
    "registry_entries",
    "registry_portal",
    "registry_remove",
    "skills_page",
]
