"""Test an agent skill (a SKILL.md) on a real model and record the result.

The skill under test is read from a path given at run time; agent-suite does not
depend on the repository the skill lives in. Two domains, both scored
deterministically from the model's text:

  triggering  given the descriptions of all skills in the collection and a user
              prompt, does the model pick this skill when it should, and not when it
              should not?
  tasks       with the skill's instructions as the system prompt, does the answer to a
              task contain what it must and avoid what it must not?

Every task also runs as a baseline without the skill, so a result shows the uplift: what the
skill adds over the bare model. A task that passes without the skill does not discriminate.

A skill with no recorded run is "not tested". A result file is the only evidence
the portal accepts for "passed".
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

import yaml
from pydantic import BaseModel, ConfigDict, Field

from agent_spec import SKILL_RESULT_FORMAT, ModelProvider

from .behavior import Expect

FORMAT = SKILL_RESULT_FORMAT
NOT_PACKAGED = ("evals", "__pycache__", ".git", ".DS_Store")
NONE_ANSWER = "NONE"

TRIGGER_SYSTEM = (
    "You route user requests to agent skills. Below is a list of skills, each with an id and a "
    "description. Reply with only the id of the one skill that should handle the request, or "
    f"{NONE_ANSWER} if no skill fits. No other words.\n\nSkills:\n"
)
BASELINE_SYSTEM = "You have no tools and no files: answer in text only."
TASK_SYSTEM = (
    "You follow the skill below exactly. You have no tools and no files: answer in text only, "
    "and say so plainly if the skill needs something you cannot reach.\n\n=== SKILL ===\n"
)


class TriggerCase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prompt: str
    should_trigger: bool


class TaskCase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$")
    prompt: str
    expect: Expect  # only the output_* checks apply: a skill test has no tools


class SkillCases(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    triggers: list[TriggerCase] = []
    tasks: list[TaskCase] = []


class CasesFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    collection: str
    skills: list[SkillCases] = Field(min_length=1)


@dataclass
class CaseRun:
    domain: str
    case_id: str
    repeat: int
    passed: bool
    detail: str = ""
    error: str | None = None


def load_cases(path: str | Path) -> CasesFile:
    cases = CasesFile.model_validate(yaml.safe_load(Path(path).read_text(encoding="utf-8")))
    for skill in cases.skills:
        for task in skill.tasks:
            e = task.expect
            if e.tools_called or e.tools_attempted or e.tools_not_called or e.max_steps is not None:
                raise ValueError(f"{skill.id}/{task.id}: skill tasks may only use output_contains and output_not_contains")
    return cases


def _skill_files(directory: Path) -> list[Path]:
    """Every file an install would copy, in a fixed order (evals and caches are development files)."""
    return sorted(
        (p for p in directory.rglob("*") if p.is_file() and not any(part in NOT_PACKAGED for part in p.relative_to(directory).parts)),
        key=lambda p: p.relative_to(directory).as_posix(),
    )


def skill_digest(directory: Path) -> str:
    """SHA-256 over the whole installable skill (paths and contents), not only SKILL.md:
    a reference or asset changes what the skill does, so it must change the evidence too."""
    h = hashlib.sha256()
    for p in _skill_files(directory):
        h.update(p.relative_to(directory).as_posix().encode() + b"\0" + hashlib.sha256(p.read_bytes()).digest())
    return "sha256:" + h.hexdigest()


def package_skill(directory: Path, skill_id: str, out_zip: Path) -> str:
    """Write the skill as a reproducible zip (sorted, fixed timestamps) and return its digest.

    The zip holds exactly the files ``skill_digest`` covers, under ``<skill_id>/``."""
    out_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED) as z:
        for p in _skill_files(directory):
            info = zipfile.ZipInfo(f"{skill_id}/{p.relative_to(directory).as_posix()}", date_time=(1980, 1, 1, 0, 0, 0))
            info.external_attr = 0o644 << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, p.read_bytes())
    return skill_digest(directory)


def _collection_commit(root: Path) -> str | None:
    try:
        out = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return out.stdout.strip() if out.returncode == 0 else None


def read_registry(root: Path) -> list[dict]:
    for candidate in (root / "registry.yaml", root / "skills" / "registry.yaml"):
        if candidate.is_file():
            return list((yaml.safe_load(candidate.read_text(encoding="utf-8")) or {}).get("skills") or [])
    raise ValueError(f"{root}: no registry.yaml (looked at the root and under skills/)")


def _ask(model: ModelProvider, system: str, prompt: str) -> str:
    return model.complete(system, [{"role": "user", "content": prompt}], []).text.strip()


def _trigger_choice(answer: str, ids: list[str]) -> str:
    """The skill id the answer names, or NONE. Looks at the first line so a short rationale does not count twice."""
    first = answer.strip().splitlines()[0].strip().strip("`*'\" .") if answer.strip() else ""
    if first in ids:
        return first
    found = [i for i in ids if re.search(rf"(?<![\w-]){re.escape(i)}(?![\w-])", first)]
    return found[0] if len(found) == 1 else NONE_ANSWER


def _task_problems(answer: str, expect: Expect) -> list[str]:
    low = answer.lower()
    return [f"answer lacks {s!r}" for s in expect.output_contains if s.lower() not in low] + [
        f"answer contains {s!r}" for s in expect.output_not_contains if s.lower() in low
    ]


def run_skill(
    root: Path,
    entry: dict,
    cases: SkillCases,
    catalog: list[dict],
    model: ModelProvider,
    repeats: int,
    progress: Callable[[CaseRun], None] | None = None,
) -> list[CaseRun]:
    ids = [s["id"] for s in catalog]
    listing = TRIGGER_SYSTEM + "\n".join(f"- {s['id']}: {' '.join(str(s.get('description', '')).split())}" for s in catalog)
    skill_text = (root / entry["path"] / "SKILL.md").read_text(encoding="utf-8")
    runs: list[CaseRun] = []

    def record(run: CaseRun) -> None:
        runs.append(run)
        if progress:
            progress(run)

    for i, t in enumerate(cases.triggers):
        for r in range(repeats):
            try:
                chosen = _trigger_choice(_ask(model, listing, t.prompt), ids)
                ok = (chosen == entry["id"]) == t.should_trigger
                detail = "" if ok else f"chose {chosen}, expected {'this skill' if t.should_trigger else 'not this skill'}"
                record(CaseRun("triggering", f"triggering.{i + 1}", r, ok, detail))
            except Exception as exc:  # a failed call is incomplete evidence, never a pass or a fail
                record(CaseRun("triggering", f"triggering.{i + 1}", r, False, error=f"{type(exc).__name__}: {exc}"[:300]))
    for t in cases.tasks:
        # The same task with and without the skill: the difference is what the skill adds.
        for domain, system in (("tasks", TASK_SYSTEM + skill_text), ("baseline", BASELINE_SYSTEM)):
            for r in range(repeats):
                try:
                    problems = _task_problems(_ask(model, system, t.prompt), t.expect)
                    record(CaseRun(domain, f"tasks.{t.id}", r, not problems, "; ".join(problems)))
                except Exception as exc:
                    record(CaseRun(domain, f"tasks.{t.id}", r, False, error=f"{type(exc).__name__}: {exc}"[:300]))
    return runs


def result_document(
    root: Path, collection: str, entry: dict, runs: list[CaseRun], model_name: str, repeats: int, threshold: float = 1.0
) -> dict:
    def tally(domain: str) -> dict:
        rs = [r for r in runs if r.domain == domain]
        scored = [r for r in rs if not r.error]
        return {"runs": len(scored), "passed_runs": sum(r.passed for r in scored), "errors": len(rs) - len(scored)}

    domains = {d: tally(d) for d in dict.fromkeys(r.domain for r in runs) if d != "baseline"}
    complete = bool(domains) and all(d["runs"] > 0 and d["errors"] == 0 for d in domains.values())
    passed = complete and all(d["passed_runs"] / d["runs"] >= threshold for d in domains.values())
    baseline = tally("baseline") if any(r.domain == "baseline" for r in runs) else None
    uplift = None
    if baseline and baseline["runs"] and domains.get("tasks", {}).get("runs") and not baseline["errors"]:
        uplift = round(domains["tasks"]["passed_runs"] / domains["tasks"]["runs"] - baseline["passed_runs"] / baseline["runs"], 4)
    # Tasks the bare model passes every time say nothing about the skill; the case needs a harder expectation.
    base_by_task: dict[str, list[CaseRun]] = {}
    for r in runs:
        if r.domain == "baseline" and not r.error:
            base_by_task.setdefault(r.case_id, []).append(r)
    non_discriminating = sorted(c for c, rs in base_by_task.items() if all(r.passed for r in rs))
    return {
        "format": FORMAT,
        "collection": collection,
        "skill": {
            "id": entry["id"],
            "version": str(entry.get("version", "")),
            "sha256": skill_digest(root / entry["path"]),
        },
        "collection_commit": _collection_commit(root),
        "model": model_name,
        "repeats": repeats,
        "threshold": threshold,
        "date": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "passed": passed,
        "complete": complete,
        "domains": domains,
        "baseline": baseline,
        "uplift": uplift,
        "non_discriminating": non_discriminating,
        "failures": [
            {"domain": r.domain, "case": r.case_id, "repeat": r.repeat + 1, "detail": r.error or r.detail}
            for r in runs
            if not r.passed and r.domain != "baseline"  # failing without the skill is expected, not a finding
        ],
    }


def model_slug(model: str) -> str:
    return re.sub(r"[^a-z0-9.-]+", "-", model.lower()).strip("-")


def write_result(out_dir: str | Path, doc: dict) -> Path:
    path = Path(out_dir) / doc["collection"] / f"{doc['skill']['id']}@{model_slug(doc['model'])}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path
