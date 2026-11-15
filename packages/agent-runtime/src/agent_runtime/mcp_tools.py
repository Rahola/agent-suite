"""Tools served by MCP servers, as a ToolRegistry.

Each server is a separate process or service; the agent holds no tool code.
A tools config names the servers:

    servers:
      - name: docs
        transport: http
        url_env: DOCS_MCP_URL        # where it lives differs per environment
        token_env: DOCS_MCP_TOKEN    # optional bearer token, by variable name
      - name: local
        transport: stdio
        command: ["python", "-m", "my_tools_server"]
        pass_env: [MY_TOOLS_API_KEY]   # a stdio server sees only these, plus a minimal default set

Tool output is untrusted data. Nothing here changes enforcement: every call
still passes the policy check in the agent loop before it reaches a server.
"""

from __future__ import annotations

import asyncio
import os
import threading
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .tools import Tool, ToolRegistry

MCP_PREFIX = "mcp:"


class McpError(RuntimeError):
    pass


class ServerConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$")
    transport: Literal["stdio", "http"]
    command: list[str] = []
    pass_env: list[str] = []  # environment variables a stdio server may see, by name; nothing else is inherited
    url: str | None = None
    url_env: str | None = None
    token_env: str | None = None
    timeout_s: float = Field(default=30.0, gt=0)

    @model_validator(mode="after")
    def _check(self) -> "ServerConfig":
        if self.transport == "stdio" and not self.command:
            raise ValueError(f"server {self.name!r}: stdio transport needs command")
        if self.transport == "http" and not (self.url or self.url_env):
            raise ValueError(f"server {self.name!r}: http transport needs url or url_env")
        return self

    def resolved_url(self) -> str:
        url = (os.environ.get(self.url_env) if self.url_env else None) or self.url
        if not url:
            raise McpError(f"server {self.name!r}: environment variable {self.url_env} is not set")
        return url


class ToolsConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    servers: list[ServerConfig] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique(self) -> "ToolsConfig":
        names = [s.name for s in self.servers]
        if len(set(names)) != len(names):
            raise ValueError("duplicate server names")
        return self


def load_tools_config(path: str | Path) -> ToolsConfig:
    return ToolsConfig.model_validate(yaml.safe_load(Path(path).read_text(encoding="utf-8")))


_DEVNULL = None


def _error_stream():
    """Where a stdio server's stderr goes: ours when it is a real file, otherwise nowhere.

    The server is a subprocess and needs a real file descriptor; a captured or
    redirected stderr (tests, some service managers) does not have one.
    """
    import sys

    global _DEVNULL
    try:
        sys.stderr.fileno()
        return sys.stderr
    except (AttributeError, OSError, ValueError):
        if _DEVNULL is None:
            _DEVNULL = open(os.devnull, "w")  # noqa: SIM115 - one handle, shared by every connection
        return _DEVNULL


class _Connection:
    """One MCP session, kept open on a background event loop so sync code can call it."""

    def __init__(self, config: ServerConfig, cwd: Path, loop: asyncio.AbstractEventLoop):
        self.config, self.cwd, self.loop = config, cwd, loop
        self._lock = threading.Lock()
        self._broken = False
        self._connect()

    def _connect(self) -> None:
        self._broken = False
        self.client: Any = None
        self._ready = threading.Event()
        self._stop: asyncio.Event | None = None
        self._error: BaseException | None = None
        self._task = asyncio.run_coroutine_threadsafe(self._serve(), self.loop)
        if not self._ready.wait(self.config.timeout_s):
            self._task.cancel()
            raise McpError(f"MCP server {self.config.name!r} did not answer within {self.config.timeout_s:.0f} s")
        if self._error is not None:
            raise McpError(f"cannot connect to MCP server {self.config.name!r}: {self._error}") from self._error

    def _server(self) -> Any:
        from mcp import StdioServerParameters

        if self.config.transport == "stdio":
            from mcp.client.stdio import get_default_environment

            from mcp.client.stdio import stdio_client

            env = {**get_default_environment(), **{n: os.environ[n] for n in self.config.pass_env if n in os.environ}}
            params = StdioServerParameters(command=self.config.command[0], args=self.config.command[1:], cwd=str(self.cwd), env=env)
            return stdio_client(params, errlog=_error_stream())
        url = self.config.resolved_url()
        token = os.environ.get(self.config.token_env) if self.config.token_env else None
        if self.config.token_env and not token:
            raise McpError(f"server {self.config.name!r}: environment variable {self.config.token_env} is not set")
        if not token:
            return url
        from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client

        return streamable_http_client(url, http_client=create_mcp_http_client(headers={"Authorization": f"Bearer {token}"}))

    async def _serve(self) -> None:
        from mcp import Client

        self._stop = asyncio.Event()
        try:
            async with Client(self._server(), read_timeout_seconds=self.config.timeout_s) as client:
                self.client = client
                self._ready.set()
                await self._stop.wait()
        except BaseException as exc:  # reported to the caller thread
            self._error = exc
            self._ready.set()

    def _run(self, make_coro: Any) -> Any:
        """Run one request. If the session has ended (server restarted, connection dropped),
        reconnect first. A request that fails is never sent twice: a tool call may not be repeatable."""
        with self._lock:
            if self._broken or self._task.done():
                self._end_session()
                self._connect()
        if self._error is not None or self.client is None:
            raise McpError(f"MCP server {self.config.name!r} is not connected")
        try:
            return asyncio.run_coroutine_threadsafe(make_coro(), self.loop).result(self.config.timeout_s + 5)
        except TimeoutError as exc:
            raise McpError(f"MCP server {self.config.name!r} timed out") from exc
        except McpError:
            raise
        except Exception as exc:
            if isinstance(exc, (ConnectionError, EOFError, OSError)) or "closed" in str(exc).lower():
                self._broken = True  # the next request starts a new session
            raise McpError(f"MCP server {self.config.name!r}: {type(exc).__name__}: {exc}") from exc

    def list_tools(self) -> list[Any]:
        return list(self._run(lambda: self.client.list_tools()).tools)

    def call(self, name: str, arguments: dict[str, Any]) -> str:
        result = self._run(lambda: self.client.call_tool(name, arguments))
        text = "\n".join(getattr(c, "text", "") for c in result.content if getattr(c, "text", None))
        if result.is_error:
            raise McpError(text or f"tool {name} failed")
        return text

    def _end_session(self) -> None:
        if self._stop is not None:
            self.loop.call_soon_threadsafe(self._stop.set)
        try:
            self._task.result(5)
        except Exception:
            pass

    def close(self) -> None:
        self._end_session()


class McpTools:
    """All servers of one tools config. Connections stay open until close()."""

    def __init__(self, config: ToolsConfig, cwd: str | Path = "."):
        try:
            import mcp  # noqa: F401
        except ImportError as exc:
            raise McpError('MCP tools need the MCP SDK: pip install "mcp"') from exc
        self._loop = asyncio.new_event_loop()
        threading.Thread(target=self._loop.run_forever, daemon=True, name="mcp-tools").start()
        self._connections: list[_Connection] = []
        self._tools: list[Tool] = []
        try:
            for server in config.servers:
                connection = _Connection(server, Path(cwd), self._loop)
                self._connections.append(connection)
                for t in connection.list_tools():
                    if any(t.name == existing.name for existing in self._tools):
                        raise McpError(f"tool {t.name!r} is offered by more than one MCP server")
                    self._tools.append(Tool(
                        name=t.name, description=t.description or "", parameters=dict(t.input_schema or {}),
                        fn=lambda _c=connection, _n=t.name, **arguments: _c.call(_n, arguments),
                    ))
        except BaseException:
            self.close()
            raise

    def registry(self) -> ToolRegistry:
        return ToolRegistry(list(self._tools))

    def close(self) -> None:
        for connection in self._connections:
            connection.close()
        self._loop.call_soon_threadsafe(self._loop.stop)


_OPEN: dict[str, McpTools] = {}


def mcp_registry(config_path: str | Path) -> ToolRegistry:
    """Registry for a tools config file; connections are opened once per process and reused."""
    key = str(Path(config_path).resolve())
    if key not in _OPEN:
        _OPEN[key] = McpTools(load_tools_config(key), Path(key).parent)
    return _OPEN[key].registry()


def close_all() -> None:
    for tools in _OPEN.values():
        tools.close()
    _OPEN.clear()
