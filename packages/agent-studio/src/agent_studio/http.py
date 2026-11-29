"""The studio's one HTTP JSON client (ADR 0020 S7): the agents' API and the Access keys."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any


class HttpError(RuntimeError):
    """The call failed; the message names who did not answer and why, ready to show."""


def json_request(url: str, *, token: str = "", body: dict[str, Any] | None = None, timeout: float = 30.0,
                 label: str | None = None) -> Any:
    """GET ``url``, or POST ``body`` as JSON, and return the decoded answer. ``label`` names the callee in errors."""
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    data = None
    if body is not None:
        data, headers["Content-Type"] = json.dumps(body).encode(), "application/json"
    request = urllib.request.Request(url, data=data, headers=headers, method="POST" if data is not None else "GET")
    who = label or url
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as exc:
        try:
            detail = json.loads(exc.read()).get("error", "")
        except (json.JSONDecodeError, AttributeError, ValueError):
            detail = ""
        raise HttpError(f"{who} answered HTTP {exc.code}" + (f": {detail}" if detail else "")) from exc
    except (urllib.error.URLError, TimeoutError, ConnectionError, json.JSONDecodeError) as exc:
        raise HttpError(f"{who} cannot be reached: {getattr(exc, 'reason', exc)}") from exc
