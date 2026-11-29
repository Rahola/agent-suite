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
    "agent_ops": "agent-ops",
    "agent_studio": "agent-studio",
}

ALLOWED = {
    "agent_spec": set(),
    # agent_providers only in the server entry point, to resolve the configured model.
    "agent_runtime": {"agent_spec", "agent_providers"},
    # The factory reaches runtimes through an adapter loaded by name, never by import. Until the farm and the CLI move
    # (S5c, S5d of ADR 0020) the factory also calls agent-ops, inside functions only: see the test below.
    "agent_factory": {"agent_spec", "agent_testsuite", "agent_ops"},
    "agent_providers": {"agent_spec"},
    # Optional and imported lazily: only commands that need a real model load it.
    "agent_testsuite": {"agent_spec", "agent_providers"},
    # The runner calls the existing checks and the factory's signing as libraries; nothing imports it.
    "agent_pipeline": {"agent_spec", "agent_testsuite", "agent_factory"},
    # The web UI over the chain (ADR 0019): it calls the libraries and the agents' HTTP API; nothing imports it.
    # Operating deployed agents (ADR 0020): the registry and portal, the skill catalog, the approvals client.
    "agent_ops": {"agent_spec", "agent_testsuite", "agent_factory"},
    "agent_studio": {"agent_spec", "agent_testsuite", "agent_factory", "agent_pipeline", "agent_ops", "agent_providers"},
}

# Allowed for now, only inside functions (so that importing either package never imports the other half-made) and
# only in the listed modules, so that the direction cannot spread. S5c and S5d remove them, and this entry with them.
TEMPORARY = {("agent_factory", "agent_ops"): {"__init__.py", "cli.py", "farm/check.py", "farm/render.py"}}  # __init__: registry_entries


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


def module_level_imports(source: str) -> set[str]:
    """Top packages imported at module level (not inside a function or class)."""
    found = set()
    for node in ast.parse(source).body:
        if isinstance(node, ast.Import):
            found |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            found.add(node.module.split(".")[0])
    return found


def imports_of(source: str) -> set[str]:
    """Top packages imported anywhere in the source, inside functions included."""
    found = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            found |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            found.add(node.module.split(".")[0])
    return found


@pytest.mark.parametrize("package, other", sorted(TEMPORARY))
def test_a_temporary_direction_stays_in_its_listed_modules(repo_root, package, other):
    src = repo_root / "packages" / PACKAGES[package] / "src" / package
    users = {p.relative_to(src).as_posix() for p in src.rglob("*.py") if other in imports_of(p.read_text(encoding="utf-8"))}
    assert users <= TEMPORARY[(package, other)], f"{package} imports {other} outside {sorted(TEMPORARY[(package, other)])}: {sorted(users - TEMPORARY[(package, other)])}"


@pytest.mark.parametrize("package, other", sorted(TEMPORARY))
def test_a_temporary_direction_is_used_inside_functions_only(repo_root, package, other):
    src = repo_root / "packages" / PACKAGES[package] / "src" / package
    eager = [str(p.relative_to(repo_root)) for p in sorted(src.rglob("*.py")) if other in module_level_imports(p.read_text(encoding="utf-8"))]
    assert not eager, f"{package} imports {other} at module level in {eager}; {other} imports {package}, so that is a cycle"


def test_the_temporary_check_catches_a_module_level_import():
    assert "agent_ops" in module_level_imports("from agent_ops import registry_add\n")
    assert "agent_ops" not in module_level_imports("def f():\n    from agent_ops import registry_add\n")


# --- public APIs only (ADR 0020, S1) ------------------------------------------------------------
#
# Across packages, code may import only the names a package exports in its ``__all__`` (and dunders
# such as ``__version__``), from the package itself, never from one of its modules. It holds for
# ``src/``, ``tests/`` and ``tools/``. The exceptions are listed here, each with its reason.

ENTRY_POINTS = {  # tests and tools only: importing ``main`` from these is using the command, as its console script does
    "agent_factory.cli", "agent_pipeline.cli", "agent_testsuite.cli", "agent_runtime.server",
}
TEST_SEAMS = {  # tests and tools only; a module, however it is imported (``import a.b``, ``from a import b``, ``from a.b import x``)
    "agent_runtime.adapter": "the factory loads the runtime adapter by name (ADR 0010); tests load it the same way",
}


def _owner(path: Path, root: Path) -> str:
    parts = path.relative_to(root).parts
    return parts[1].replace("-", "_") if parts[0] == "packages" else parts[0]


def public_api_violations(source: str, owner: str, is_test: bool) -> list[str]:
    """Every import in ``source`` that reaches past another package's public API."""
    import importlib

    out = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".")[0]
                if top in PACKAGES and top != owner and "." in alias.name and not (is_test and alias.name in TEST_SEAMS):
                    out.append(f"line {node.lineno}: import {alias.name}")
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            top = node.module.split(".")[0]
            if top not in PACKAGES or top == owner:
                continue
            names = [a.name for a in node.names]
            for name in names:
                if name.startswith("_") and not (name.startswith("__") and name.endswith("__")):
                    out.append(f"line {node.lineno}: private name {node.module}.{name}")
            if "." in node.module:
                if is_test and node.module in ENTRY_POINTS and names == ["main"]:
                    continue
                if is_test and node.module in TEST_SEAMS:
                    continue
                out.append(f"line {node.lineno}: from {node.module} import {', '.join(names)} (import from {top} instead)")
                continue
            package = importlib.import_module(top)
            exported = set(getattr(package, "__all__", []))
            for name in names:
                if name.startswith("__") and name.endswith("__"):
                    if not hasattr(package, name):
                        out.append(f"line {node.lineno}: {top}.{name} does not exist")
                    continue
                if name in exported:
                    continue
                if is_test and f"{top}.{name}" in TEST_SEAMS:
                    continue
                out.append(f"line {node.lineno}: {top}.{name} is not in {top}.__all__")
    return out


def _sources(root: Path):
    for folder in ("packages", "tests", "tools", "examples"):
        for path in sorted((root / folder).rglob("*.py")):
            if "__pycache__" in path.parts or ".venv" in path.parts:
                continue
            is_test = "tests" in path.relative_to(root).parts or folder == "tools"
            yield path, _owner(path, root), is_test


def test_packages_use_only_each_others_public_api(repo_root):
    problems = []
    for path, owner, is_test in _sources(repo_root):
        problems += [f"{path.relative_to(repo_root)} {p}" for p in
                     public_api_violations(path.read_text(encoding="utf-8"), owner, is_test)]
    assert not problems, "imports past a public API (ADR 0020):\n" + "\n".join(problems)


@pytest.mark.parametrize("source, owner, is_test, expected", [
    ("from agent_pipeline.runner import run", "agent_studio", False, "import from agent_pipeline instead"),
    ("from agent_testsuite import _call", "agent_factory", True, "private name"),
    ("from agent_factory import attest", "agent_studio", False, "not in agent_factory.__all__"),
    ("import agent_pipeline.runner", "tools", True, "import agent_pipeline.runner"),
    ("from agent_factory.cli import main", "agent_studio", False, "import from agent_factory instead"),  # entry points: tests only
    ("from agent_testsuite import __nothing__", "agent_factory", False, "does not exist"),
    ("from agent_factory import attest as attest_module", "agent_pipeline", True, "not in agent_factory.__all__"),  # seam gone (S4)
])
def test_the_rule_catches_a_planted_deep_import(source, owner, is_test, expected):
    assert any(expected in p for p in public_api_violations(source, owner, is_test))


@pytest.mark.parametrize("source, owner, is_test", [
    ("from agent_pipeline import run", "agent_studio", False),
    ("from agent_factory.cli import main", "agent_pipeline", True),
    ("from agent_testsuite import __version__", "agent_factory", False),
    ("import agent_runtime.adapter", "agent_pipeline", True),  # a listed test seam
    ("from agent_pipeline.runner import run", "agent_pipeline", False),  # inside its own package
])
def test_the_rule_allows_public_names_entry_points_and_listed_seams(source, owner, is_test):
    assert public_api_violations(source, owner, is_test) == []


@pytest.mark.parametrize("package", sorted(set(PACKAGES) - {"agent_studio"}))
def test_every_exported_name_exists(package):
    import importlib

    module = importlib.import_module(package)
    missing = [n for n in getattr(module, "__all__", []) if not hasattr(module, n)]
    assert not missing, f"{package}.__all__ names {missing}, which it does not define"
