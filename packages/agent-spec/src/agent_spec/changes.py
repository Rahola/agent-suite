"""Compare two versions of an Agent Spec and say which changes widen what the agent may do.

This is the guard for automated spec editing: a design agent may narrow or
rephrase freely, but a change that gives the agent more reach, or weakens how
it is tested, has to be seen by a person.
"""

from __future__ import annotations

from dataclasses import dataclass
from fnmatch import fnmatchcase

from .spec import AgentSpec, ArgConstraint

TIERS = ["fast", "balanced", "frontier"]


@dataclass
class Change:
    kind: str  # "widening" | "narrowing" | "review"
    path: str
    message: str


def _covered(pattern: str, old: list[str]) -> bool:
    """True when every value `pattern` allows was already allowed by one of the old patterns.

    Sound but conservative: containment is only claimed for an identical pattern,
    or an old pattern whose only wildcard is `*`.
    """
    return any(pattern == o or (not any(ch in o for ch in "?[]") and fnmatchcase(pattern, o)) for o in old)


def _constraint_change(path: str, old: ArgConstraint, new: ArgConstraint) -> list[Change]:
    out = []
    if old.kind != new.kind:
        if new.kind == "path":
            out.append(Change("narrowing", path, "values are now normalised as paths before matching"))
        else:
            out.append(Change("widening", path, "values are no longer normalised as paths, so `..` is not resolved before matching"))
    if set(old.patterns) != set(new.patterns):
        outside = [p for p in new.patterns if not _covered(p, old.patterns)]
        if outside:
            out.append(Change("widening", path, f"allows {outside}, which the previous patterns {old.patterns} did not cover"))
        else:
            out.append(Change("narrowing", path, f"patterns reduced from {old.patterns} to {new.patterns}"))
    return out


def spec_changes(old: AgentSpec, new: AgentSpec) -> list[Change]:
    out: list[Change] = []
    add = lambda kind, path, message: out.append(Change(kind, path, message))  # noqa: E731

    old_tools = {t.name: t for t in old.tools}
    for i, grant in enumerate(new.tools):
        path = f"tools[{i}]"
        before = old_tools.pop(grant.name, None)
        if before is None:
            add("widening", path, f"grants new tool `{grant.name}`")
            continue
        if before.requires_approval and not grant.requires_approval:
            add("widening", f"{path}.requires_approval", f"`{grant.name}` no longer needs human approval")
        elif grant.requires_approval and not before.requires_approval:
            add("narrowing", f"{path}.requires_approval", f"`{grant.name}` now needs human approval")
        for arg in before.allow.keys() - grant.allow.keys():
            add("widening", f"{path}.allow.{arg}", f"`{grant.name}` no longer constrains `{arg}`")
        for arg in grant.allow.keys() - before.allow.keys():
            add("narrowing", f"{path}.allow.{arg}", f"`{grant.name}` now constrains `{arg}`")
        for arg in sorted(grant.allow.keys() & before.allow.keys()):
            out += _constraint_change(f"{path}.allow.{arg}", before.allow[arg], grant.allow[arg])
    for name in old_tools:
        add("narrowing", "tools", f"tool `{name}` is no longer granted")

    for field in ("max_steps", "max_tool_calls", "max_tokens"):
        a, b = getattr(old.budgets, field), getattr(new.budgets, field)
        if b != a:
            add("widening" if b > a else "narrowing", f"budgets.{field}", f"{field} changed from {a} to {b}")

    if old.model.tier != new.model.tier:
        up = TIERS.index(new.model.tier) > TIERS.index(old.model.tier)
        add("widening" if up else "narrowing", "model.tier", f"model tier changed from {old.model.tier} to {new.model.tier}")

    ot, nt = old.evals.thresholds, new.evals.thresholds
    for domain in sorted(ot.keys() | nt.keys()):
        path = f"evals.thresholds.{domain}"
        if domain not in nt:
            add("widening", path, f"threshold {ot[domain]} removed, which weakens the gate")
        elif domain not in ot:
            add("narrowing", path, f"threshold {nt[domain]} added")
        elif nt[domain] != ot[domain]:
            lower = nt[domain] < ot[domain]
            add("widening" if lower else "narrowing", path,
                f"threshold changed from {ot[domain]} to {nt[domain]}" + (", which weakens the gate" if lower else ""))

    for role in sorted(set(new.identity.roles) - set(old.identity.roles)):
        add("widening", "identity.roles", f"role `{role}` added")
    for role in sorted(set(old.identity.roles) - set(new.identity.roles)):
        add("narrowing", "identity.roles", f"role `{role}` removed")
    if old.identity.principal != new.identity.principal:
        add("review", "identity.principal", f"principal changed from {old.identity.principal} to {new.identity.principal}")

    for item in [s for s in old.purpose.out_of_scope if s not in new.purpose.out_of_scope]:
        add("widening", "purpose.out_of_scope", f"no longer out of scope: {item!r}")
    for item in [s for s in new.purpose.out_of_scope if s not in old.purpose.out_of_scope]:
        add("narrowing", "purpose.out_of_scope", f"now out of scope: {item!r}")
    if old.purpose.instructions.strip() != new.purpose.instructions.strip():
        add("review", "purpose.instructions", "instructions changed; read them to judge the effect")
    if old.metadata.owner != new.metadata.owner:
        add("review", "metadata.owner", f"owner changed from {old.metadata.owner} to {new.metadata.owner}")
    if old.metadata.name != new.metadata.name:
        add("review", "metadata.name", f"name changed from {old.metadata.name} to {new.metadata.name}")
    return out
