#!/usr/bin/env python3
"""Install, print and check this repository's agent skills.

A skill is a directory with a SKILL.md (Markdown with YAML frontmatter). It is
written for any agent; this tool only puts it where a given agent looks.

    python tools/skills.py list
    python tools/skills.py check
    python tools/skills.py print agent-spec-from-need            # paste into any agent
    python tools/skills.py install --all --agent claude-code     # ~/.claude/skills/
    python tools/skills.py install policy-from-governance --agent generic --dest ./my-skills
    python tools/skills.py install --all --agent cursor --dest . --unverified

Targets:
    claude-code  the skill directory under <dest>/.claude/skills/ (default dest: home directory)
    generic      the skill directory under <dest>/
    cursor       a rule file <dest>/.cursor/rules/<id>.mdc (only SKILL.md; not verified)
    print        SKILL.md to standard output

Only the agents a skill lists in skills/registry.yaml have been verified with it.
Installing for another agent needs --unverified. Development files (evals/) are
never installed.
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
REGISTRY = ROOT / "skills" / "registry.yaml"
CLAUDE_LINKS = ROOT / ".claude" / "skills"
TARGETS = ("claude-code", "generic", "cursor")
NOT_INSTALLED = ("evals",)
FRONTMATTER_KEYS = {"name", "version", "description", "category", "tags", "agents", "requires_tools"}


class SkillError(RuntimeError):
    pass


def load_registry() -> list[dict]:
    data = yaml.safe_load(REGISTRY.read_text(encoding="utf-8")) or {}
    skills = data.get("skills")
    if not isinstance(skills, list) or not skills:
        raise SkillError(f"{REGISTRY}: no skills listed")
    return skills


def frontmatter(skill_md: Path) -> tuple[dict, str]:
    text = skill_md.read_text(encoding="utf-8")
    if not text.startswith("---\n"):
        raise SkillError(f"{skill_md}: missing YAML frontmatter")
    head, sep, body = text[4:].partition("\n---\n")
    if not sep:
        raise SkillError(f"{skill_md}: frontmatter is not closed")
    try:
        meta = yaml.safe_load(head) or {}
    except yaml.YAMLError as exc:
        raise SkillError(f"{skill_md}: frontmatter is not valid YAML: {exc}") from exc
    if not isinstance(meta, dict):
        raise SkillError(f"{skill_md}: frontmatter is not a mapping")
    return meta, body


def find(skill_id: str) -> dict:
    for entry in load_registry():
        if entry["id"] == skill_id:
            return entry
    known = ", ".join(e["id"] for e in load_registry())
    raise SkillError(f"unknown skill {skill_id!r}; known: {known}")


def check() -> list[str]:
    """Everything that would make a skill load wrongly or not at all."""
    problems = []
    seen = set()
    for entry in load_registry():
        sid = entry.get("id", "?")
        if sid in seen:
            problems.append(f"{sid}: listed twice in the registry")
        seen.add(sid)
        directory = ROOT / entry.get("path", "")
        skill_md = directory / "SKILL.md"
        if not skill_md.is_file():
            problems.append(f"{sid}: {skill_md.relative_to(ROOT)} not found")
            continue
        try:
            meta, body = frontmatter(skill_md)
        except SkillError as exc:
            problems.append(str(exc))
            continue
        unknown = set(meta) - FRONTMATTER_KEYS
        if unknown:
            problems.append(f"{sid}: unknown frontmatter keys {sorted(unknown)}")
        for key in ("name", "version", "category", "agents"):
            registry_value = sid if key == "name" else entry.get(key)
            if meta.get(key) != registry_value:
                problems.append(f"{sid}: frontmatter {key}={meta.get(key)!r} differs from the registry ({registry_value!r})")
        if directory.name != sid:
            problems.append(f"{sid}: directory is named {directory.name!r}")
        for agent in meta.get("agents") or []:
            if agent not in TARGETS:
                problems.append(f"{sid}: agent {agent!r} has no install target")
        for word in ("references/", "assets/", "scripts/"):
            if word in body and not (directory / word.rstrip("/")).is_dir():
                problems.append(f"{sid}: SKILL.md points to {word} but the skill has no such directory")
        link = CLAUDE_LINKS / sid
        if not link.is_symlink():
            problems.append(f"{sid}: .claude/skills/{sid} is not a symlink to {entry['path']}")
        elif link.resolve() != directory.resolve():
            problems.append(f"{sid}: .claude/skills/{sid} points to {link.resolve()}, not {directory}")
    for link in CLAUDE_LINKS.iterdir() if CLAUDE_LINKS.is_dir() else []:
        if link.name not in seen:
            problems.append(f".claude/skills/{link.name} is not in the registry")
    return problems


def _copy(source: Path, target: Path, force: bool) -> None:
    if target.exists() or target.is_symlink():
        if not force:
            raise SkillError(f"{target} exists; use --force to replace it")
        shutil.rmtree(target) if target.is_dir() and not target.is_symlink() else target.unlink()
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source, target, ignore=shutil.ignore_patterns(*NOT_INSTALLED))


def install(skill_id: str, agent: str, dest: Path | None, force: bool, unverified: bool) -> Path:
    entry = find(skill_id)
    if agent not in entry.get("agents", []) and not unverified:
        raise SkillError(f"{skill_id} has not been verified with {agent}; "
                         f"verified: {', '.join(entry.get('agents', []))}. Use --unverified to install anyway.")
    source = ROOT / entry["path"]
    if agent == "claude-code":
        target = (dest or Path.home()) / ".claude" / "skills" / skill_id
        _copy(source, target, force)
        return target
    if agent == "generic":
        if dest is None:
            raise SkillError("--agent generic needs --dest")
        target = dest / skill_id
        _copy(source, target, force)
        return target
    if agent == "cursor":
        if dest is None:
            raise SkillError("--agent cursor needs --dest (the project root)")
        meta, body = frontmatter(source / "SKILL.md")
        description = " ".join(str(meta.get("description", "")).split())
        target = dest / ".cursor" / "rules" / f"{skill_id}.mdc"
        if target.exists() and not force:
            raise SkillError(f"{target} exists; use --force to replace it")
        target.parent.mkdir(parents=True, exist_ok=True)
        rule = "---\n" + yaml.safe_dump({"description": description, "alwaysApply": False}, sort_keys=False) + "---\n" + body
        target.write_text(rule, encoding="utf-8")
        return target
    raise SkillError(f"unknown agent {agent!r}; choose from {', '.join(TARGETS)}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="skills.py", description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list", help="list skills, versions and verified agents")
    sub.add_parser("check", help="check registry, frontmatter and Claude Code links")
    p = sub.add_parser("print", help="print a skill's SKILL.md, to paste into any agent")
    p.add_argument("skill")
    p = sub.add_parser("install", help="install skills where an agent looks for them")
    p.add_argument("skills", nargs="*")
    p.add_argument("--all", action="store_true")
    p.add_argument("--agent", required=True, choices=TARGETS)
    p.add_argument("--dest", type=Path, help="destination root (see targets above)")
    p.add_argument("--force", action="store_true", help="replace an existing install")
    p.add_argument("--unverified", action="store_true", help="allow an agent the skill has not been verified with")
    args = parser.parse_args(argv)

    try:
        if args.command == "list":
            for e in load_registry():
                print(f"{e['id']:<26} {e['version']:<8} {e['category']:<11} verified: {', '.join(e['agents'])}")
                print(f"{'':<26} {e['description']}")
            return 0
        if args.command == "check":
            problems = check()
            for problem in problems:
                print(f"FAIL {problem}")
            if not problems:
                print(f"ok: {len(load_registry())} skill(s), registry, frontmatter and links agree")
            return 1 if problems else 0
        if args.command == "print":
            sys.stdout.write((ROOT / find(args.skill)["path"] / "SKILL.md").read_text(encoding="utf-8"))
            return 0
        ids = args.skills
        if args.all:  # every skill verified with this agent; the others only with --unverified, and said so
            ids = [e["id"] for e in load_registry() if args.unverified or args.agent in e.get("agents", [])]
            for e in load_registry():
                if e["id"] not in ids:
                    print(f"skipped {e['id']}: not verified with {args.agent} yet (--unverified to include it)", file=sys.stderr)
        if not ids:
            raise SkillError("name the skills to install, or use --all")
        if args.agent == "cursor":
            print("note: the cursor target has not been verified with Cursor", file=sys.stderr)
        for sid in ids:
            print(f"installed {sid} -> {install(sid, args.agent, args.dest, args.force, args.unverified)}")
        return 0
    except SkillError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
