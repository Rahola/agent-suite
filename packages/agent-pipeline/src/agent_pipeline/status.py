"""``agent-pipeline status``: the ledger in a readable form, after its signature is verified."""

from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path

from agent_spec.ledger import STAGE_ORDER, Ledger, Revision

from .approvals import describe_pending
from .runner import check_name
from .signing import PUBLIC_KEY_FILE, SIGNATURE_FILE, verified_ledger


def _why(stage: str, rev: Revision | None) -> str:
    if rev is None:
        return ""
    if rev.status == "failed":
        failed = [c for c in rev.checks if c.exit != 0]
        if failed:
            first = failed[0].findings[0] if failed[0].findings else ""
            return f"{check_name(failed[0])} failed" + (f": {first}" if first else "")
        return rev.note or "failed"
    if rev.status == "waiting-approval":
        return "waiting for a listed approver to approve the spec" if stage == "static" else "waiting for a listed approver"
    if rev.status == "approved" and rev.approval:
        return f"approved by {rev.approval.by} at {rev.approval.at:%Y-%m-%d %H:%M} UTC"
    if rev.status == "stale":
        return "an input changed after this revision; it runs again" + (" (its approval no longer counts)" if rev.approval else "")
    return rev.note or ""


G2_TARGET_MINUTES = 30  # hands-on work per run besides the approvals and the final review (ADR 0015 decision 11)


def _waiting(ledger: Ledger) -> timedelta:
    """Time revisions spent waiting for a person: from finishing to being approved."""
    total = timedelta()
    for revs in ledger.stages.values():
        for r in revs:
            if r.approval and r.finished:
                total += max(r.approval.at - r.finished, timedelta())
    return total


def _times(ledger: Ledger) -> list[str]:
    revisions = [r for revs in ledger.stages.values() for r in revs]
    started = [r.started for r in revisions if r.started]
    finished = [r.finished for r in revisions if r.finished]
    lines = []
    if started and finished:
        wall: timedelta = max(finished) - min(started)
        lines.append(f"wall time {wall}, of which waiting for a person {_waiting(ledger)}")
    minutes = sum(e.minutes or 0 for e in ledger.events)
    verdict = "within" if minutes <= G2_TARGET_MINUTES else "over"
    lines.append(f"hands-on minutes reported: {minutes} of the {G2_TARGET_MINUTES}-minute target ({verdict}; "
                 f"{len(ledger.events)} recorded human action(s))")
    return lines


def describe_cost(cost) -> str:
    """One line: the tokens, the EUR figure, and what it was counted with (#38)."""
    text = f"{cost.input_tokens} input + {cost.output_tokens} output tokens"
    if cost.eur is not None:
        text += f", {cost.eur:.4f} EUR"
        if cost.price:
            text += f" at {cost.price.input}/{cost.price.output} EUR per million input/output tokens"
    else:
        text += ", not counted in EUR" + (f" (access {cost.access})" if cost.access and cost.access != "api" else "")
    if cost.profile:
        text += f" (profile {cost.profile}, access {cost.access}" + \
            (f", provider config sha256 {cost.providers_sha256[:12]}…" if cost.providers_sha256 else ", built-in profile") + ")"
    return text


def _costs(ledger: Ledger) -> list[str]:
    revisions = [r for r in ledger.stages.get("behaviour", []) if r.cost]
    if not revisions:
        return []
    out = ["behaviour cost:"]
    out += [f"  revision {r.revision} ({r.provenance or 'interrupted'}): {describe_cost(r.cost)}" for r in revisions]
    paid = [r.cost.eur for r in revisions if r.cost.eur is not None]
    if len(revisions) > 1 and paid:
        out.append(f"  all revisions: {sum(paid):.4f} EUR")
    return out


def _events(ledger: Ledger) -> list[str]:
    out = []
    for e in ledger.events:
        what = f"{e.action} {e.stage} revision {e.revision}" if e.stage else e.action
        extra = "".join([f", {e.minutes} min" if e.minutes is not None else "", f": {e.note}" if e.note else ""])
        out.append(f"  {e.at:%Y-%m-%d %H:%M} UTC  {what} by {e.by} (key {e.keyid}){extra}")
    return out


def render(ledger: Ledger, keyid: str, key_source: str) -> str:
    out = [
        f"run {ledger.run} · subject {ledger.subject} · status {ledger.status}",
        f"pipeline {ledger.pipeline.path} sha256 {ledger.pipeline.sha256[:12]}…",
        f"signature verified: key {keyid} ({key_source})",
        "",
        f"{'stage':<10} {'rev':>3}  {'status':<17} why",
    ]
    names = [*STAGE_ORDER, *(s for s in ledger.stages if s not in STAGE_ORDER)]
    for stage in names:
        rev = ledger.latest(stage)
        out.append(f"{stage:<10} {rev.revision if rev else '-':>3}  {rev.status if rev else 'not-run':<17} {_why(stage, rev)}".rstrip())
    costs = _costs(ledger)
    if costs:
        out += ["", *costs]
    if ledger.events:
        out += ["", "human actions:", *_events(ledger)]
    out += ["", *_times(ledger)]
    out += ["", "identity in v0.1 is a name and a key file: a verified approval shows that a listed approver's key signed it, not who held the key"]
    return "\n".join(out)


def status(run_dir: str | Path, public_key: str | Path | None = None, as_json: bool = False) -> str:
    run_dir = Path(run_dir)
    ledger = verified_ledger(run_dir, public_key_path=public_key)
    envelope = json.loads((run_dir / SIGNATURE_FILE).read_text(encoding="utf-8"))
    keyid = (envelope.get("signatures") or [{}])[0].get("keyid", "?")
    source = f"the key you gave, {public_key}" if public_key else f"{PUBLIC_KEY_FILE} in the run directory; give --public-key to check against a key you trust"
    pending = describe_pending(run_dir, ledger)
    if as_json:
        data = ledger.model_dump(mode="json", exclude_none=True)
        return json.dumps({"signature": {"verified": True, "keyid": keyid, "key": str(public_key) if public_key else PUBLIC_KEY_FILE},
                           "pending_approvals": pending, "ledger": data}, indent=2, ensure_ascii=False)
    text = render(ledger, keyid, source)
    return text + ("\n\npending approvals:\n" + "\n".join(f"  {p}" for p in pending) if pending else "")
