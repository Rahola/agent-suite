"""The approver's side of held tool calls (ADR 0018): list, show, approve and deny over HTTP.

The running agent keeps the requests; this only talks to its ``/approvals`` endpoints with the
approver token. ``approve`` sends the digest of the call the approver looked at, so a request
that is not exactly what was shown cannot be approved.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

from agent_factory import FactoryError


def _call(url: str, token: str, body: dict[str, Any] | None = None, timeout: float = 30.0) -> Any:
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Authorization": f"Bearer {token}"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, headers=headers, method="POST" if data is not None else "GET")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as exc:
        try:
            detail = json.loads(exc.read()).get("error", "")
        except (json.JSONDecodeError, AttributeError, ValueError):
            detail = ""
        raise FactoryError(f"{url}: HTTP {exc.code}" + (f": {detail}" if detail else "")) from exc
    except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
        raise FactoryError(f"cannot reach {url}: {getattr(exc, 'reason', exc)}") from exc


def list_requests(url: str, token: str, status: str | None = "pending") -> list[dict[str, Any]]:
    return _call(url.rstrip("/") + "/approvals" + (f"?status={status}" if status else ""), token)


def get_request(url: str, token: str, request_id: str) -> dict[str, Any]:
    return _call(f"{url.rstrip('/')}/approvals/{request_id}", token)


def decide(url: str, token: str, request_id: str, decision: str, by: str, digest: str | None, note: str = "") -> dict[str, Any]:
    body = {"decision": decision, "by": by, "note": note}
    if digest is not None:
        body["digest"] = digest
    return _call(f"{url.rstrip('/')}/approvals/{request_id}", token, body)


def describe(req: dict[str, Any]) -> str:
    """What the approver must see: the exact call that will run, and the model's words marked as untrusted."""
    lines = [
        f"request:  {req['id']} ({req['status']})",
        f"agent:    {req['agent']} ({req['bundle_digest'][:19]})",
        f"tool:     {req['tool']}" + (f" ({req['tool_description']})" if req.get("tool_description") else ""),
        "arguments, exactly as they will be used:",
        *("  " + line for line in json.dumps(req["arguments"], indent=2, ensure_ascii=False).splitlines()),
        f"digest:   {req['digest']}",
        f"task:     {req['task']}",
        f"expires:  {req['expires']}",
    ]
    if req.get("model_text"):
        lines.append(f"the model's own words (untrusted, may be wrong or misleading): {req['model_text']}")
    if req["status"] != "pending":
        lines.append(f"decided:  {req['status']} by {req['decided_by']} at {req['decided_at']}" + (f": {req['note']}" if req.get("note") else ""))
        if req.get("result"):
            lines.append(f"result:   {req['result']}")
        if req.get("error"):
            lines.append(f"error:    {req['error']}")
    return "\n".join(lines)
