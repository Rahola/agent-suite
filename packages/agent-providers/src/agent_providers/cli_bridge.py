"""Text backend that runs a vendor's own command-line client.

This is the route for subscriptions (Claude Pro/Max, ChatGPT plans and so on):
they do not come with an API key, but the vendor's CLI can log in with them.
The CLI is used as a plain text model: its own tools are switched off in the
command line, and tool calling is layered on top by ``PromptedToolsModel``.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess

from .errors import ProviderError
from .prompted import TextResult


def _parse_claude_json(stdout: str) -> TextResult:
    try:
        data = json.loads(stdout)
    except json.JSONDecodeError as exc:
        raise ProviderError(f"claude CLI did not return JSON: {stdout[:200]}") from exc
    if data.get("is_error"):
        raise ProviderError(f"claude CLI reported an error: {str(data.get('result'))[:300]}")
    usage = data.get("usage") or {}
    return TextResult(
        text=str(data.get("result") or ""),
        input_tokens=sum(int(usage.get(k) or 0) for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")),
        output_tokens=int(usage.get("output_tokens") or 0),
    )


PARSERS = {"text": lambda stdout: TextResult(text=stdout.strip()), "claude-json": _parse_claude_json}


class CliBackend:
    """Runs ``command`` once per model turn.

    Placeholders ``{model}``, ``{system}`` and ``{prompt}`` are substituted in
    the arguments. Without ``{prompt}`` the prompt goes to stdin; without
    ``{system}`` the system prompt is put in front of the prompt.
    """

    def __init__(
        self,
        command: list[str],
        model: str = "",
        *,
        output: str = "text",
        unset_env: list[str] | None = None,
        timeout_s: float = 300.0,
        name: str = "",
        run=subprocess.run,
    ):
        if output not in PARSERS:
            raise ProviderError(f"unknown CLI output format {output!r}; use one of {sorted(PARSERS)}")
        self.command = command
        self.model = model
        self.output = output
        self.unset_env = unset_env or []
        self.timeout_s = timeout_s
        self.name = name or command[0]
        self._run = run

    def complete_text(self, system: str, prompt: str) -> TextResult:
        joined = " ".join(self.command)
        if "{system}" not in joined and system:
            prompt = f"{system}\n\n{prompt}"
        args = [a.replace("{model}", self.model).replace("{system}", system).replace("{prompt}", prompt) for a in self.command]
        stdin = None if "{prompt}" in joined else prompt
        env = {k: v for k, v in os.environ.items() if k not in self.unset_env}
        if shutil.which(args[0], path=env.get("PATH")) is None:
            raise ProviderError(f"{self.name}: command {args[0]!r} not found on PATH")
        try:
            done = self._run(args, input=stdin, capture_output=True, text=True, timeout=self.timeout_s, env=env)
        except subprocess.TimeoutExpired as exc:
            raise ProviderError(f"{self.name}: no answer within {self.timeout_s:.0f} s") from exc
        if done.returncode != 0:
            detail = (done.stderr or done.stdout or "").strip()[:300]
            raise ProviderError(f"{self.name}: exit code {done.returncode}: {detail}")
        return PARSERS[self.output](done.stdout)
