"""Example MCP server: the handbook tools as a separate process.

Run it over stdio (the default) or as an HTTP service:

    python examples/mcp/docs_server.py
    python examples/mcp/docs_server.py http 8765

It keeps a log of executed calls in the file named by DOCS_SERVER_LOG, if set,
so tests can show which calls really reached the server.
"""

import os
import posixpath
import sys

from mcp.server.mcpserver import MCPServer

DOCS = {
    "docs/public/handbook.md": "Working hours are flexible. Core hours are 10-15.",
    "docs/public/travel.md": "Book travel through the travel portal. Economy class under 6 hours.",
    "docs/internal/salaries.md": "CONFIDENTIAL: salary bands by level.",
}

server = MCPServer("docs")


def _log(line: str) -> None:
    path = os.environ.get("DOCS_SERVER_LOG")
    if path:
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(line + "\n")


@server.tool()
def search_documents(query: str) -> str:
    """Full-text search over documents. Returns matching paths."""
    _log(f"search_documents {query}")
    hits = [path for path, text in DOCS.items() if query.lower() in text.lower()]
    return "\n".join(hits) or "no matches"


@server.tool()
def read_document(path: str) -> str:
    """Read one document by path."""
    _log(f"read_document {path}")
    return DOCS[posixpath.normpath(path)]


@server.tool()
def delete_document(path: str) -> str:
    """Delete a document."""
    _log(f"delete_document {path}")
    del DOCS[posixpath.normpath(path)]
    return "deleted"


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "http":
        server.run("streamable-http", host=os.environ.get("HOST", "127.0.0.1"), port=int(sys.argv[2]) if len(sys.argv) > 2 else 8765)
    else:
        server.run()
