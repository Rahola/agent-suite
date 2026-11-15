"""What the factory needs from this runtime. The factory loads it by name, never by import.

Another runtime becomes buildable by providing a module with the same names.
"""

from __future__ import annotations

import importlib

from agent_spec import AgentSpec, ModelProvider, Target

from .agent import Agent
from .tools import ToolRegistry

NAME = "agent-runtime"
DEFAULT_TOOLS = "agent_runtime.reference:reference_registry"
SERVER_COMMAND = ["python", "-m", "agent_runtime.server"]
PORT = 8080

# Built once and shared by every agent image. The build context is the repository root.
RUNTIME_DOCKERFILE = """\
FROM python:3.12-slim
COPY packages/agent-spec /src/agent-spec
COPY packages/agent-providers /src/agent-providers
COPY packages/agent-runtime /src/agent-runtime
# Behind a TLS-inspecting proxy, pass its CA as a build secret; it is not stored in the image:
#   docker build --secret id=pip_ca,src=/path/to/ca.crt ...
RUN --mount=type=secret,id=pip_ca,required=false \\
    if [ -f /run/secrets/pip_ca ]; then export PIP_CERT=/run/secrets/pip_ca; fi \\
    && pip install --no-cache-dir /src/agent-spec "/src/agent-providers[anthropic]" /src/agent-runtime \\
    && rm -rf /src \\
    && useradd --uid 10001 --no-create-home agent
USER 10001
EXPOSE 8080
ENTRYPOINT ["python", "-m", "agent_runtime.server"]
"""


def load_registry(tools_ref: str) -> ToolRegistry:
    """A fresh tool registry from ``module:function``."""
    module, _, attr = tools_ref.partition(":")
    if not attr:
        raise ValueError(f"tools reference must be 'module:function', got {tools_ref!r}")
    return getattr(importlib.import_module(module), attr)()


def target(spec: AgentSpec, tools_ref: str = DEFAULT_TOOLS) -> Target:
    """The agent as it will be served, for in-process testing by the build stage."""

    def build(model: ModelProvider) -> Agent:
        return Agent(spec, model, load_registry(tools_ref))

    return Target(build=build, tools=load_registry(tools_ref).all())
