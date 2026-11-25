"""Stage 4, static checks (ADR 0015 decision 1): no agent, no model, no network.

The checks are the existing ones, called as libraries:

- ``validate`` of the spec, the policy and the catalog;
- ``lint`` of the spec against the policy and the catalog;
- ``spec diff`` against the spec of the last approved revision, if there is one;
  a widening change fails the stage;
- ``policy sources --strict``, when the pipeline names source documents.

Each check returns a ledger ``Check``: the equivalent command, an exit code (0 passed,
1 failed) and the findings.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from agent_spec import AgentSpec, load_spec
from agent_spec.catalog import ToolCatalog, check_catalog, load_catalog
from agent_spec.changes import spec_changes
from agent_spec.governance import Policy, check_spec, load_policy, verify_sources
from agent_spec.ledger import Check
from agent_spec.pipeline import Pipeline

TEXT_SUFFIXES = {".md", ".txt", ".markdown", ".rst"}


@dataclass
class Loaded:
    spec: AgentSpec | None = None
    policy: Policy | None = None
    catalog: ToolCatalog | None = None


def _error(exc: Exception) -> str:
    return " ".join(str(exc).split())[:500]


def validate(pipeline: Pipeline, base: Path, loaded: Loaded) -> Check:
    s = pipeline.subject
    findings: list[str] = []
    try:
        loaded.spec = load_spec(base / s.spec)
    except (ValidationError, OSError, ValueError) as exc:
        findings.append(f"{s.spec}: {_error(exc)}")
    try:
        loaded.policy = load_policy(base / s.policy)
    except (ValidationError, OSError, ValueError) as exc:
        findings.append(f"{s.policy}: {_error(exc)}")
    if s.catalog:
        try:
            loaded.catalog = load_catalog(base / s.catalog)
        except (ValidationError, OSError, ValueError) as exc:
            findings.append(f"{s.catalog}: {_error(exc)}")
    files = " ".join(f for f in (s.spec, s.policy, s.catalog) if f)
    return Check(command=f"agent-suite validate {files}", exit=1 if findings else 0, findings=findings)


def lint(pipeline: Pipeline, loaded: Loaded) -> Check:
    s = pipeline.subject
    command = f"agent-suite lint {s.spec} --policy {s.policy}" + (f" --catalog {s.catalog}" if s.catalog else "")
    if loaded.spec is None or loaded.policy is None or (s.catalog and loaded.catalog is None):
        return Check(command=command, exit=1, findings=["not run: the spec, the policy or the catalog is not valid"])
    violations = (check_catalog(loaded.spec, loaded.catalog) if loaded.catalog else []) + check_spec(loaded.spec, loaded.policy)
    findings = [f"{v.severity.upper()} {v.rule_id} {v.spec_path}: {v.message} -> {v.recommendation}" for v in violations]
    return Check(command=command, exit=1 if violations else 0, findings=findings)


def spec_diff(pipeline: Pipeline, loaded: Loaded, approved_copy: Path | None) -> Check:
    """Compare with the spec as it was approved. A widening change fails the stage until a person approves it."""
    s = pipeline.subject
    if approved_copy is None:
        return Check(command="agent-suite spec diff", exit=0, findings=["no approved revision yet: nothing to compare against"])
    command = f"agent-suite spec diff {approved_copy.as_posix()} {s.spec}"
    if loaded.spec is None:
        return Check(command=command, exit=1, findings=["not run: the spec is not valid"])
    try:
        old = load_spec(approved_copy)
    except (ValidationError, OSError, ValueError) as exc:
        return Check(command=command, exit=1, findings=[f"the approved spec cannot be read: {_error(exc)}"])
    changes = spec_changes(old, loaded.spec)
    findings = [f"{c.kind}: {c.path}: {c.message}" for c in changes]
    widening = any(c.kind == "widening" for c in changes)
    if widening:
        findings.append("a widening change needs a person's approval of a new spec; it is not passed by the static checks")
    return Check(command=command, exit=1 if widening else 0, findings=findings)


def _documents(base: Path, sources: list[str]) -> tuple[dict[str, str], list[str]]:
    files: list[Path] = []
    for rel in sources:
        path = base / rel
        files += sorted(f for f in path.rglob("*") if f.is_file() and f.suffix.lower() in TEXT_SUFFIXES) if path.is_dir() else [path]
    documents, problems = {}, []
    for f in files:
        try:
            documents[f.relative_to(base).as_posix()] = f.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            problems.append(f"{f.relative_to(base).as_posix()}: cannot be read as UTF-8 text ({_error(exc)}); convert it to text first")
    if not documents and not problems:
        problems.append("no text or Markdown files found in the sources; convert PDF or Word documents to text first")
    return documents, problems


def policy_sources(pipeline: Pipeline, base: Path, loaded: Loaded) -> Check:
    s = pipeline.subject
    command = f"agent-suite policy sources {s.policy} --sources {' '.join(s.sources)} --strict"
    if loaded.policy is None:
        return Check(command=command, exit=1, findings=["not run: the policy is not valid"])
    documents, problems = _documents(base, s.sources)
    issues = verify_sources(loaded.policy, documents, strict=True) if documents else []
    findings = problems + [f"{i.rule_id}: {i.problem}: {i.detail}" for i in issues]
    return Check(command=command, exit=1 if findings else 0, findings=findings)


def run_checks(pipeline: Pipeline, base: Path, approved_copy: Path | None) -> list[Check]:
    loaded = Loaded()
    checks = [validate(pipeline, base, loaded), lint(pipeline, loaded), spec_diff(pipeline, loaded, approved_copy)]
    if pipeline.subject.sources:
        checks.append(policy_sources(pipeline, base, loaded))
    return checks


def inputs(pipeline: Pipeline) -> list[str]:
    """The files the static checks read, relative to the pipeline file (the pipeline file itself is added by the runner)."""
    s = pipeline.subject
    return [f for f in (s.spec, s.policy, s.catalog) if f] + list(s.sources)
