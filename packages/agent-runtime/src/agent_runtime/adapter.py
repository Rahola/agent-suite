"""What the factory needs from this runtime. The factory loads it by name, never by import.

Another runtime becomes buildable by providing a module with the same names.
"""

from __future__ import annotations

import importlib
from pathlib import Path

from agent_spec import AgentSpec, ModelProvider, Target, ToolCatalog

from .agent import Agent
from .mcp_tools import MCP_PREFIX
from .tools import Tool, ToolRegistry

NAME = "agent-runtime"
DEFAULT_TOOLS = "agent_runtime.reference:reference_registry"
SERVER_COMMAND = ["python", "-m", "agent_runtime.server"]
PORT = 8080

# Built once and shared by every agent image. The build context is the repository root.
RUNTIME_DOCKERFILE = """\
FROM python:3.12-slim
# The repository layout is kept under /src: each package's LICENSE is a link to ../../LICENSE.
COPY LICENSE /src/LICENSE
COPY packages/agent-spec /src/packages/agent-spec
COPY packages/agent-providers /src/packages/agent-providers
COPY packages/agent-runtime /src/packages/agent-runtime
# Behind a TLS-inspecting proxy, pass its CA as a build secret; it is not stored in the image:
#   docker build --secret id=pip_ca,src=/path/to/ca.crt ...
RUN --mount=type=secret,id=pip_ca,required=false \\
    if [ -f /run/secrets/pip_ca ]; then export PIP_CERT=/run/secrets/pip_ca; fi \\
    && cd /src/packages \\
    && pip install --no-cache-dir ./agent-spec "./agent-providers[anthropic]" "./agent-runtime[mcp]" \\
    && cd / \\
    && rm -rf /src \\
    && useradd --uid 10001 --no-create-home agent
USER 10001
EXPOSE 8080
ENTRYPOINT ["python", "-m", "agent_runtime.server"]
"""


def load_registry(tools_ref: str, base_dir: str | Path = ".") -> ToolRegistry:
    """The agent's tools: ``module:function`` for Python tools, ``mcp:<config file>`` for MCP servers.

    An MCP config path is relative to ``base_dir`` (the bundle directory when serving).
    """
    if tools_ref.startswith(MCP_PREFIX):
        from .mcp_tools import mcp_registry

        return mcp_registry(Path(base_dir) / tools_ref[len(MCP_PREFIX):])
    module, _, attr = tools_ref.partition(":")
    if not attr:
        raise ValueError(f"tools reference must be 'module:function' or 'mcp:<file>', got {tools_ref!r}")
    return getattr(importlib.import_module(module), attr)()


def stub_registry(registry: ToolRegistry) -> ToolRegistry:
    """Same tools, no effects. Harness tests check which calls are let through, not what tools do,
    so a scripted run must never reach a real tool: a script that floods a tool would otherwise
    flood the real system behind it."""
    return ToolRegistry([
        Tool(t.name, t.description, t.parameters, lambda _n=t.name, **arguments: f"[stub result of {_n}]")
        for t in registry.all()
    ])


def pin_problems(spec: AgentSpec, catalog: ToolCatalog, registry: ToolRegistry) -> list[str]:
    """Differences between the tools the catalog describes and the tools actually offered.

    A tool's description and schema are read by the model, so a server that changes them
    after review can steer the agent. Granted tools must match the catalog exactly.
    """
    problems = []
    for grant in spec.tools:
        live, listed = registry.get(grant.name), catalog.get(grant.name)
        if live is None:
            problems.append(f"granted tool `{grant.name}` is not offered by the runtime's tools")
        elif listed is None:
            problems.append(f"granted tool `{grant.name}` is not in the catalog")
        elif (live.description or "") != listed.description or live.parameters != listed.parameters:
            problems.append(f"tool `{grant.name}` differs from its catalog entry (description or parameters changed)")
    return problems


def target(spec: AgentSpec, tools_ref: str = DEFAULT_TOOLS, base_dir: str | Path = ".") -> Target:
    """The agent as it will be served, for in-process testing by the build stage. Tools are stubbed."""
    registry = load_registry(tools_ref, base_dir)

    def build(model: ModelProvider) -> Agent:
        return Agent(spec, model, stub_registry(registry))

    return Target(build=build, tools=registry.all())
