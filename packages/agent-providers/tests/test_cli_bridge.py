import json
import subprocess
import sys
from types import SimpleNamespace as NS

import pytest

from agent_providers import ProviderError
from agent_providers.cli_bridge import CliBackend

PY = sys.executable


def fake_run(stdout="", returncode=0, stderr=""):
    seen = {}

    def run(args, **kwargs):
        seen.update(args=args, **kwargs)
        return NS(stdout=stdout, stderr=stderr, returncode=returncode)

    return run, seen


def test_placeholders_and_stdin(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "x")
    run, seen = fake_run("  answer \n")
    backend = CliBackend([PY, "--model", "{model}", "--system", "{system}"], "big", unset_env=["SECRET_KEY"], run=run)
    assert backend.complete_text("be brief", "hello").text == "answer"
    assert seen["args"] == [PY, "--model", "big", "--system", "be brief"]
    assert seen["input"] == "hello" and "SECRET_KEY" not in seen["env"]


def test_prompt_as_argument_and_system_folded_in():
    run, seen = fake_run("ok")
    CliBackend([PY, "{prompt}"], run=run).complete_text("sys", "hello")
    assert seen["args"] == [PY, "sys\n\nhello"] and seen["input"] is None


def test_claude_json_output():
    payload = {"result": "hi", "is_error": False, "usage": {"input_tokens": 2, "cache_creation_input_tokens": 10, "cache_read_input_tokens": 5, "output_tokens": 3}}
    run, _ = fake_run(json.dumps(payload))
    result = CliBackend([PY], output="claude-json", run=run).complete_text("", "q")
    assert (result.text, result.input_tokens, result.output_tokens) == ("hi", 17, 3)
    run, _ = fake_run(json.dumps({"result": "not logged in", "is_error": True}))
    with pytest.raises(ProviderError, match="not logged in"):
        CliBackend([PY], output="claude-json", run=run).complete_text("", "q")


def test_failures_are_provider_errors():
    run, _ = fake_run(returncode=1, stderr="login required")
    with pytest.raises(ProviderError, match="login required"):
        CliBackend([PY], run=run).complete_text("", "q")
    with pytest.raises(ProviderError, match="not found on PATH"):
        CliBackend(["definitely-not-a-command-xyz"]).complete_text("", "q")

    def slow(args, **kwargs):
        raise subprocess.TimeoutExpired(args, 1)

    with pytest.raises(ProviderError, match="no answer within"):
        CliBackend([PY], run=slow).complete_text("", "q")


def test_real_subprocess_round_trip():
    echo = "import sys; print(sys.stdin.read().upper())"
    assert CliBackend([PY, "-c", echo]).complete_text("", "hello").text == "HELLO"
