"""Define in the studio (#53, PR 3): a policy from governance text, an agent from a need.

A draft is made by a model that follows the repository's own skill (``policy-from-governance`` or
``agent-spec-from-need``), and is only a proposal (AGENTS.md): it is shown next to the results of
the same checks the commands run, a person edits it, and a person with the ``define`` right approves
it. The model's output is untrusted text until then.

**Cost.** Every draft has a budget in EUR. Before the call the studio works out an upper bound:
every character of the prompt counted as a token, plus the output cap, at the model's price. A
draft whose bound is over the budget, or whose model has no price, is refused before anything is
sent. The real cost, from the provider's token counts, is shown after the call.
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import yaml

from .config import StudioConfig

NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
MAX_SOURCE = 200_000  # characters of governance text or need per draft
SKILLS = {"policy": "governance/policy-from-governance", "agent": "design/agent-spec-from-need"}
FENCE = re.compile(r"```(?:yaml|yml)?[ \t]*\n(.*?)```", re.S)


class DefineError(RuntimeError):
    """The draft or the action was refused; the message says why."""


ModelFactory = Callable[[str, int, str | None], Any]  # (model ref, max output tokens, providers) -> ModelProvider


def default_model(ref: str, max_output_tokens: int, providers: str | None):
    """The draft's model, with its output capped so the upper bound of the cost holds."""
    from agent_providers import build_model as build, profile_of, split_ref

    profile, model = profile_of(ref, config=providers)
    capped = profile.model_copy(update={"max_output_tokens": max_output_tokens,
                                        "params": {**profile.params, "max_tokens": max_output_tokens}})
    return build(capped, model, name=f"{split_ref(ref)[0]}:{model}")


def price(ref: str, providers: str | None) -> tuple[float, float] | None:
    from agent_testsuite import model_price

    return model_price(ref, providers)


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


@dataclass
class Draft:
    kind: str  # policy | agent
    name: str
    files: dict[str, str]  # file name in the workspace -> text
    cost: dict[str, Any]


class Workspace:
    """Drafts and approved files, one directory per policy or agent:

        workspace/policies/<name>/policy.yaml, sources/*.md, draft.json, approval.json
        workspace/agents/<name>/agent.yaml, tasks.yaml, need.md, draft.json, approval.json
    """

    def __init__(self, config: StudioConfig, model_factory: ModelFactory = default_model,
                 price_of: Callable[[str, str | None], tuple[float, float] | None] = price):
        self.config, self.model_factory, self.price_of = config, model_factory, price_of
        self.root = config.path(config.define.workspace)
        self._spend_lock = threading.Lock()

    def folder(self, kind: str, name: str) -> Path:
        if kind not in SKILLS or not NAME.match(name):
            raise DefineError("a name is 1-63 lowercase letters, digits and hyphens")
        return self.root / ("policies" if kind == "policy" else "agents") / name

    def names(self, kind: str) -> list[str]:
        base = self.root / ("policies" if kind == "policy" else "agents")
        return sorted(p.name for p in base.iterdir() if p.is_dir() and NAME.match(p.name)) if base.is_dir() else []

    def read(self, kind: str, name: str, file: str) -> str | None:
        path = self.folder(kind, name) / file
        return path.read_text(encoding="utf-8") if path.is_file() else None

    def meta(self, kind: str, name: str, file: str) -> dict[str, Any] | None:
        text = self.read(kind, name, file)
        return json.loads(text) if text else None

    # --- drafting ------------------------------------------------------------------------------

    def _skill(self, kind: str) -> str:
        path = self.config.path(self.config.define.skills) / SKILLS[kind] / "SKILL.md"
        if not path.is_file():
            raise DefineError(f"the skill {SKILLS[kind]} is not at {path}; set define.skills in studio.yaml")
        return path.read_text(encoding="utf-8")

    def _call(self, kind: str, user_text: str) -> tuple[str, dict[str, Any]]:
        d = self.config.define
        providers = str(self.config.path(d.providers)) if d.providers else None
        system = self._skill(kind) + "\n\n" + _STUDIO_NOTE[kind]
        try:
            p = self.price_of(d.model, providers)
        except ValueError as exc:
            raise DefineError(f"the draft model {d.model} cannot be used: {exc}") from exc
        if p is None:
            raise DefineError(f"{d.model} has no price in its provider profile, so the draft's cost cannot be bounded; "
                              "add prices for it to the providers file")
        # Every character counted as a token: a safe upper bound for the input, whatever the tokenizer.
        bound = ((len(system) + len(user_text)) * p[0] + d.max_output_tokens * p[1]) / 1_000_000
        if bound > d.budget_eur:
            raise DefineError(f"this draft could cost up to {bound:.4f} EUR, over the budget of {d.budget_eur:.2f} EUR; "
                              "shorten the text or raise define.budget_eur")
        self._reserve(bound)
        try:
            model = self.model_factory(d.model, d.max_output_tokens, providers)
            turn = model.complete(system, [{"role": "user", "content": user_text}], [])
        except Exception as exc:  # provider failures are shown, not raised
            raise DefineError(f"the model call failed: {type(exc).__name__}: {exc}") from exc
        eur = (turn.input_tokens * p[0] + turn.output_tokens * p[1]) / 1_000_000
        cost = {"model": d.model, "input_tokens": turn.input_tokens, "output_tokens": turn.output_tokens,
                "eur": round(eur, 6), "upper_bound_eur": round(bound, 6), "budget_eur": d.budget_eur,
                "price_eur_per_million": list(p)}
        return turn.text or "", cost

    def _reserve(self, bound: float) -> None:
        """Count the draft's upper bound against today's budget before the call; refuse when it would go over.

        The bound, not the real cost, is counted, so a call that fails or is cut short still counts:
        the budget can only be under-used, never exceeded.
        """
        day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        path = self.root / "spend.json"
        with self._spend_lock:
            try:
                spent = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
                today = float(spent.get(day, 0.0)) if isinstance(spent, dict) else float("nan")
            except (json.JSONDecodeError, OSError, TypeError, ValueError):
                today = float("nan")
            if today != today or today < 0:  # unreadable: refuse rather than start the day's count again
                raise DefineError(f"{path} cannot be read, so today's spend is unknown and no draft is sent; fix or remove it")
            limit = self.config.define.daily_budget_eur
            if today + bound > limit:
                raise DefineError(f"today's drafts have reserved {today:.4f} EUR of the daily budget of {limit:.2f} EUR, "
                                  f"and this one could cost up to {bound:.4f} EUR; try again tomorrow or raise define.daily_budget_eur")
            self.root.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({day: round(today + bound, 6)}) + "\n", encoding="utf-8")

    def draft_policy(self, name: str, documents: dict[str, str], user: str) -> Draft:
        folder = self.folder("policy", name)
        docs = {k: v for k, v in documents.items() if v.strip()}
        if not docs or sum(len(v) for v in docs.values()) > MAX_SOURCE:
            raise DefineError(f"give one to several governance documents as text, at most {MAX_SOURCE} characters in all")
        prompt = "\n\n".join(f"=== Document: {k} ===\n{v}" for k, v in docs.items())
        text, cost = self._call("policy", prompt)
        blocks = FENCE.findall(text)
        policy = next((b for b in blocks if "kind: Policy" in b), None)
        if policy is None:
            raise DefineError("the model's answer has no ```yaml block with kind: Policy; nothing was saved")
        (folder / "sources").mkdir(parents=True, exist_ok=True)
        for i, (k, v) in enumerate(docs.items(), 1):
            (folder / "sources" / f"{i:02d}-{_slug(k)}.md").write_text(v, encoding="utf-8")
        files = {"policy.yaml": policy, "report.md": FENCE.sub("", text).strip() + "\n"}
        return self._save_draft("policy", name, files, cost, user)

    def draft_agent(self, name: str, need: str, policy_name: str | None, user: str) -> Draft:
        folder = self.folder("agent", name)
        if not need.strip() or len(need) > MAX_SOURCE:
            raise DefineError(f"describe the need, at most {MAX_SOURCE} characters")
        from agent_spec import default_agent_text, json_schema

        # Without these the model has to guess the field names: it cannot run `spec init` here.
        parts = [f"=== The need ===\n{need}",
                 f"=== The Agent Spec template ===\n{default_agent_text(name)}",
                 f"=== The Agent Spec JSON Schema ===\n{json.dumps(json_schema(), separators=(',', ':'))}"]
        if policy_name:
            policy = self.approved_text("policy", policy_name, "policy.yaml")
            if policy is None:
                raise DefineError(f"the policy {policy_name} is not approved in the workspace")
            parts.append(f"=== The organisation policy ===\n{policy}")
        catalog = self.config.path(self.config.define.catalog)
        if catalog and catalog.is_file():
            parts.append(f"=== The tool catalog ===\n{catalog.read_text(encoding='utf-8')}")
        text, cost = self._call("agent", "\n\n".join(parts))
        blocks = FENCE.findall(text)
        spec = next((b for b in blocks if "kind: Agent" in b), None)
        tasks = next((b for b in blocks if re.search(r"^tasks:", b, re.M)), None)
        if spec is None:
            raise DefineError("the model's answer has no ```yaml block with kind: Agent; nothing was saved")
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "need.md").write_text(need, encoding="utf-8")
        files = {"agent.yaml": spec, "tasks.yaml": tasks or "tasks: []\n", "design-notes.md": FENCE.sub("", text).strip() + "\n"}
        return self._save_draft("agent", name, files, cost, user, policy=policy_name)

    def _save_draft(self, kind: str, name: str, files: dict[str, str], cost: dict[str, Any], user: str,
                    policy: str | None = None) -> Draft:
        folder = self.folder(kind, name)
        folder.mkdir(parents=True, exist_ok=True)
        for file, text in files.items():
            (folder / file).write_text(text, encoding="utf-8")
        record = {"by": user, "at": _now(), "cost": cost, **({"policy": policy} if policy else {})}
        (folder / "draft.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
        (folder / "approval.json").unlink(missing_ok=True)  # a new draft is not approved
        return Draft(kind, name, files, cost)

    # --- editing, checking, approving ----------------------------------------------------------

    def save(self, kind: str, name: str, file: str, text: str) -> None:
        if file not in EDITABLE[kind]:
            raise DefineError(f"{file} cannot be edited here")
        folder = self.folder(kind, name)
        if not folder.is_dir():
            raise DefineError(f"there is no {kind} {name}; draft it first")
        (folder / file).write_text(text, encoding="utf-8")
        (folder / "approval.json").unlink(missing_ok=True)  # an edit needs a new approval

    def checks(self, kind: str, name: str) -> list[tuple[str, bool, list[str]]]:
        """(check, passed, lines) for the current files: the same checks the commands run."""
        return _policy_checks(self, name) if kind == "policy" else _agent_checks(self, name)

    def approve(self, kind: str, name: str, user: str, note: str) -> dict[str, Any]:
        """Record a person's approval of exactly the current files. Refused while a check fails."""
        results = self.checks(kind, name)
        failing = [c for c, ok, _ in results if not ok]
        if failing:
            raise DefineError(f"fix these first: {', '.join(failing)}; a finding is never fixed by loosening a rule")
        if any(c == "widening" for c, _, _ in results) and not note.strip():
            raise DefineError("the spec widens what the agent may do compared with its last approval: say why in the note")
        folder = self.folder(kind, name)
        digests = {f: hashlib.sha256((folder / f).read_bytes()).hexdigest() for f in EDITABLE[kind] if (folder / f).is_file()}
        record = {"by": user, "at": _now(), "note": note, "sha256": digests}
        (folder / "approval.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
        if kind == "agent":  # what the next draft of this agent is compared with (spec diff)
            spec = yaml.safe_load((folder / "agent.yaml").read_text(encoding="utf-8"))
            (folder / "approved-spec.json").write_text(json.dumps(spec, indent=2, default=str) + "\n", encoding="utf-8")
        return record

    def approved(self, kind: str, name: str) -> dict[str, Any] | None:
        """The approval, if it still covers the files as they are now."""
        try:
            record = self.meta(kind, name, "approval.json")
        except (json.JSONDecodeError, DefineError):
            return None
        if not record:
            return None
        folder = self.folder(kind, name)
        for f, digest in record.get("sha256", {}).items():
            if not (folder / f).is_file() or hashlib.sha256((folder / f).read_bytes()).hexdigest() != digest:
                return None
        return record

    def approved_text(self, kind: str, name: str, file: str) -> str | None:
        return self.read(kind, name, file) if self.approved(kind, name) else None


EDITABLE = {"policy": ("policy.yaml",), "agent": ("agent.yaml", "tasks.yaml")}

_STUDIO_NOTE = {
    "policy": "You are running inside agent-studio, without tools: you cannot run commands or read files. The "
              "governance documents are in the user's message. Reply with the policy as one ```yaml block (kind: Policy), "
              "every rule's quote copied verbatim from the documents, followed by the report in Markdown. "
              "The studio runs `validate` and `policy sources` on your draft, and a person approves it.",
    "agent": "You are running inside agent-studio, without tools: you cannot run commands or read files. The need, "
             "the Agent Spec template and its JSON Schema, the organisation policy and the tool catalog are in the user's "
             "message. Instead of `spec init`, start from that template: unknown fields are rejected, so use only the fields "
             "of the schema, and keep metadata.name as the template has it. Reply with the Agent Spec as one "
             "```yaml block (kind: Agent), the acceptance tasks as a second ```yaml block starting with `tasks:`, and the "
             "design notes in Markdown. The studio runs `validate`, `lint` and `spec diff` on your draft, and a person approves it.",
}


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40] or "document"


def _policy_checks(ws: Workspace, name: str) -> list[tuple[str, bool, list[str]]]:
    from pydantic import ValidationError

    from agent_spec import Policy, manual_controls, verify_sources

    folder = ws.folder("policy", name)
    text = ws.read("policy", name, "policy.yaml") or ""
    try:
        policy = Policy.model_validate(yaml.safe_load(text))
    except (ValidationError, yaml.YAMLError, ValueError, TypeError) as exc:
        return [("validate", False, [str(exc)[:2000]])]
    out = [("validate", True, [f"policy {policy.metadata.name} version {policy.metadata.version}: {len(policy.rules)} rule(s), "
                               f"{len(manual_controls(policy))} manual"])]
    docs = {p.name: p.read_text(encoding="utf-8") for p in sorted((folder / "sources").glob("*.md"))}
    issues = verify_sources(policy, docs, strict=True) if docs else []
    lines = [f"{i.rule_id}: {i.problem}: {i.detail}" for i in issues] or [f"every quote was found in {len(docs)} document(s)"]
    out.append(("policy sources --strict", not issues and bool(docs), lines if docs else ["no source documents"]))
    return out


def _agent_checks(ws: Workspace, name: str) -> list[tuple[str, bool, list[str]]]:
    from pydantic import ValidationError

    from agent_spec import AgentSpec, Policy, check_catalog, check_spec, load_catalog, spec_changes

    spec_text = ws.read("agent", name, "agent.yaml") or ""
    try:
        spec = AgentSpec.model_validate(yaml.safe_load(spec_text))
    except (ValidationError, yaml.YAMLError, ValueError, TypeError) as exc:
        return [("validate", False, [str(exc)[:2000]])]
    out = [("validate", True, [f"{spec.metadata.name}: {len(spec.tools)} tool grant(s)"])]
    if spec.metadata.name != name:
        out.append(("name", False, [f"the spec is named {spec.metadata.name!r}, but the draft is {name!r}"]))
    try:
        from agent_testsuite import TaskFile

        tasks = TaskFile.model_validate(yaml.safe_load(ws.read("agent", name, "tasks.yaml") or "tasks: []") or {"tasks": []})
        out.append(("tasks", True, [f"{len(tasks.tasks)} task(s); they run only with a real model"]))
    except (ValidationError, yaml.YAMLError, ValueError, TypeError) as exc:
        out.append(("tasks", False, [str(exc)[:2000]]))
    policy_name = (ws.meta("agent", name, "draft.json") or {}).get("policy")
    violations = []
    if policy_name:
        policy_text = ws.approved_text("policy", policy_name, "policy.yaml")
        if policy_text is None:
            out.append(("lint --policy", False, [f"the policy {policy_name} is no longer approved"]))
        else:
            violations += [(v.severity, v.rule_id, v.spec_path, v.message) for v in
                           check_spec(spec, Policy.model_validate(yaml.safe_load(policy_text)))]
    catalog = ws.config.path(ws.config.define.catalog)
    if catalog and catalog.is_file():
        violations += [(v.severity, v.rule_id, v.spec_path, v.message) for v in check_catalog(spec, load_catalog(catalog))]
    if policy_name or (catalog and catalog.is_file()):
        out.append(("lint", not violations, [f"{s.upper()} {r} {p}: {m}" for s, r, p, m in violations] or ["no violations"]))
    previous = ws.meta("agent", name, "approved-spec.json")
    if previous:
        changes = spec_changes(AgentSpec.model_validate(previous), spec)
        widening = [c for c in changes if c.kind == "widening"]
        out.append(("spec diff (against the last approved spec)", True,
                    [f"{c.kind.upper()} {c.path}: {c.message}" for c in changes] or ["no changes"]))
        if widening:
            out.append(("widening", True, ["a person approves the widening knowingly with the approval below"]))
    return out
