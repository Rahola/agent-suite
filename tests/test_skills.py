"""Agent skills: registry, frontmatter, Claude Code links and the installer (tools/skills.py)."""

import importlib.util
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("skills_tool", ROOT / "tools" / "skills.py")
skills = importlib.util.module_from_spec(spec)
spec.loader.exec_module(skills)


def test_repository_skills_are_consistent():
    assert skills.check() == []


def test_list_and_print(capsys):
    assert skills.main(["list"]) == 0
    out = capsys.readouterr().out
    assert "policy-from-governance" in out and "agent-spec-from-need" in out and "verified: claude-code, generic" in out
    assert skills.main(["print", "agent-spec-from-need"]) == 0
    printed = capsys.readouterr().out
    assert printed.startswith("---\nname: agent-spec-from-need") and "## Appendix: Task files and pattern rules" in printed


def test_skills_are_self_contained():
    """Agents that receive only SKILL.md (cursor, print) must get the whole procedure."""
    for entry in skills.load_registry():
        directory = ROOT / entry["path"]
        installed = {p.relative_to(directory).parts[0] for p in directory.rglob("*") if p.is_file()} - set(skills.NOT_INSTALLED)
        assert installed == {"SKILL.md"}, entry["id"]


def test_install_claude_code_and_generic(tmp_path, capsys):
    assert skills.main(["install", "--all", "--agent", "claude-code", "--dest", str(tmp_path)]) == 0
    assert "skipped local-server-install: not verified with claude-code yet" in capsys.readouterr().err
    for sid in ("policy-from-governance", "agent-spec-from-need"):
        installed = tmp_path / ".claude" / "skills" / sid
        assert (installed / "SKILL.md").is_file() and not (installed / "evals").exists()
    assert skills.main(["install", "policy-from-governance", "--agent", "claude-code", "--dest", str(tmp_path)]) == 1
    assert "use --force" in capsys.readouterr().err
    assert skills.main(["install", "policy-from-governance", "--agent", "claude-code", "--dest", str(tmp_path), "--force"]) == 0

    assert skills.main(["install", "agent-spec-from-need", "--agent", "generic", "--dest", str(tmp_path / "g")]) == 0
    assert (tmp_path / "g" / "agent-spec-from-need" / "SKILL.md").is_file()
    assert skills.main(["install", "agent-spec-from-need", "--agent", "generic"]) == 1
    assert "needs --dest" in capsys.readouterr().err


def test_cursor_needs_unverified_and_writes_a_rule(tmp_path, capsys):
    assert skills.main(["install", "agent-spec-from-need", "--agent", "cursor", "--dest", str(tmp_path)]) == 1
    assert "has not been verified with cursor" in capsys.readouterr().err
    assert skills.main(["install", "agent-spec-from-need", "--agent", "cursor", "--dest", str(tmp_path), "--unverified"]) == 0
    rule = (tmp_path / ".cursor" / "rules" / "agent-spec-from-need.mdc").read_text()
    head, _, body = rule[4:].partition("\n---\n")
    meta = yaml.safe_load(head)
    assert meta["alwaysApply"] is False and meta["description"].startswith("Design an AI agent")
    assert body.lstrip().startswith("# Agent Spec from a need") and "name: agent-spec-from-need" not in body


def test_check_finds_drift(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    (root / "skills" / "x" / "demo").mkdir(parents=True)
    (root / ".claude" / "skills").mkdir(parents=True)
    (root / "skills" / "x" / "demo" / "SKILL.md").write_text(
        "---\nname: demo\nversion: \"2.0.0\"\ndescription: d\ncategory: x\nagents: [claude-code, vibe]\nsurprise: 1\n---\n"
        "See references/notes.md.\n")
    (root / "skills" / "registry.yaml").write_text(yaml.safe_dump({"skills": [
        {"id": "demo", "path": "skills/x/demo", "version": "1.0.0", "category": "x", "agents": ["claude-code", "vibe"], "description": "d"}]}))
    (root / ".claude" / "skills" / "stray").mkdir()
    monkeypatch.setattr(skills, "ROOT", root)
    monkeypatch.setattr(skills, "REGISTRY", root / "skills" / "registry.yaml")
    monkeypatch.setattr(skills, "CLAUDE_LINKS", root / ".claude" / "skills")
    problems = "\n".join(skills.check())
    for expected in ("unknown frontmatter keys ['surprise']", "version='2.0.0' differs", "agent 'vibe' has no install target",
                     "points to references/", ".claude/skills/demo is not a symlink", ".claude/skills/stray is not in the registry"):
        assert expected in problems, expected
