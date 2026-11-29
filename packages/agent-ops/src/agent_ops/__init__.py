"""Operating deployed agents (ADR 0020): the registry and its portal, the skill catalog, the approvals client.

The farm with its edge moved here in S5c, and the ``agent-ops`` command in S5d (docs/design/refactoring-plan.md).
``agent-factory registry / skills / approvals / farm`` still work, with a deprecation line, until agentsuite 0.3.
"""

from .approvals import decide as decide_approval, describe as describe_approval, get_request as get_approval_request
from .approvals import list_requests as list_approval_requests
from .farm import check as check_farm, load as load_farm, render as render_farm
from .cli import main as ops_main
from .farm.edge import CLOUDFLARE, CloudflareEdge, Edge, IdentityCheck, check_routes, farm_routes, render_edge
from .registry import add as registry_add, entries as registry_entries, portal as registry_portal, remove as registry_remove
from .skills_portal import load_catalog as load_skill_catalog, skills_page

__version__ = "0.1.0"

__all__ = [
    "CLOUDFLARE",
    "CloudflareEdge",
    "Edge",
    "IdentityCheck",
    "check_farm",
    "check_routes",
    "decide_approval",
    "describe_approval",
    "farm_routes",
    "get_approval_request",
    "list_approval_requests",
    "load_farm",
    "load_skill_catalog",
    "ops_main",
    "registry_add",
    "registry_entries",
    "registry_portal",
    "registry_remove",
    "render_edge",
    "render_farm",
    "skills_page",
]
