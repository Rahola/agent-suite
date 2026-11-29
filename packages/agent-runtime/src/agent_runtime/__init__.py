"""Reference agent runtime: loop, policy enforcement and tools. Depends only on agent_spec."""

from .agent import Agent
from .policy import AllowAll, Decision, PolicyEnforcer
from .tools import Tool, ToolRegistry

__version__ = "0.1.0"

# Public API used by other packages (ADR 0020, S1): import these names from the package, not its modules.
from .mcp_tools import close_all  # noqa: E402
from .reference import reference_registry, reference_target  # noqa: E402
from .server import AgentService, serve  # noqa: E402

__all__ = [
    "Agent",
    "AgentService",
    "AllowAll",
    "Decision",
    "PolicyEnforcer",
    "Tool",
    "ToolRegistry",
    "close_all",
    "reference_registry",
    "reference_target",
    "serve",
]
