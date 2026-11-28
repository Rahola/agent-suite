"""Package boundaries: imports may only point in the allowed direction.

Keeping these one-way is what makes a package liftable into its own repo later.
"""

import ast
from pathlib import Path

import pytest

PACKAGES = {
    "agent_spec": "agent-spec",
    "agent_runtime": "agent-runtime",
    "agent_providers": "agent-providers",
    "agent_factory": "agent-factory",
    "agent_testsuite": "agent-testsuite",
    "agent_pipeline": "agent-pipeline",
    "agent_studio": "agent-studio",
}

ALLOWED = {
    "agent_spec": set(),
    # agent_providers only in the server entry point, to resolve the configured model.
    "agent_runtime": {"agent_spec", "agent_providers"},
    # The factory reaches runtimes through an adapter loaded by name, never by import.
    "agent_factory": {"agent_spec", "agent_testsuite"},
    "agent_providers": {"agent_spec"},
    # Optional and imported lazily: only commands that need a real model load it.
    "agent_testsuite": {"agent_spec", "agent_providers"},
    # The runner calls the existing checks and the factory's signing as libraries; nothing imports it.
    "agent_pipeline": {"agent_spec", "agent_testsuite", "agent_factory"},
    # The web UI over the chain (ADR 0019): it calls the libraries and the agents' HTTP API; nothing imports it.
    "agent_studio": {"agent_spec", "agent_testsuite", "agent_factory", "agent_pipeline", "agent_providers"},
}


def imported_packages(source_dir: Path) -> dict[str, set[str]]:
    found: dict[str, set[str]] = {}
    for path in source_dir.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names = [node.module]
            else:
                continue
            for name in names:
                found.setdefault(name.split(".")[0], set()).add(path.name)
    return found


@pytest.mark.parametrize("package", sorted(PACKAGES))
def test_imports_follow_allowed_direction(repo_root, package):
    source = repo_root / "packages" / PACKAGES[package] / "src" / package
    assert source.is_dir()
    imports = imported_packages(source)
    illegal = {other: files for other, files in imports.items() if other in PACKAGES and other not in ALLOWED[package] | {package}}
    assert not illegal, f"{package} must not import {illegal}"
