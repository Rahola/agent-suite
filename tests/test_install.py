"""The installer (issue #59): shellcheck, a dry run that changes nothing, the helpers, and the guide's commands.

The end-to-end run with the edge faked needs Docker and builds images, so it is a CI job (`install` in ci.yml),
not a unit test.
"""

from __future__ import annotations

import html
import http.server
import json
import os
import re
import shutil
import subprocess
import sys
import threading
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
INSTALL = ROOT / "install"
SCRIPTS = ["install.sh", "upgrade.sh", "uninstall.sh"]
GUIDES = [ROOT / "docs" / "install-with-an-agent.md", ROOT / "docs" / "studio-build-and-define.md",
          ROOT / "docs" / "guides" / "cli-quick-guide.html", ROOT / "docs" / "guides" / "studio-quick-guide.html",
          ROOT / "skills" / "operations" / "local-server-install" / "SKILL.md"]
ANSWERS = (INSTALL / "answers.example").read_text()


def helper(*args, env=None, stdin=subprocess.DEVNULL):
    return subprocess.run([sys.executable, "-I", str(INSTALL / "helpers.py"), *map(str, args)], capture_output=True, text=True,
                          env=env, stdin=stdin)


@pytest.mark.skipif(shutil.which("shellcheck") is None, reason="shellcheck is not installed (CI has it)")
def test_the_scripts_pass_shellcheck():
    done = subprocess.run(["shellcheck", "-x", *(INSTALL / s for s in [*SCRIPTS, "lib.sh"])], capture_output=True, text=True, cwd=ROOT)
    assert done.returncode == 0, done.stdout


def test_a_dry_run_shows_every_step_and_changes_nothing(tmp_path):
    target = tmp_path / "runtime"
    env = {k: v for k, v in os.environ.items() if k != "CLOUDFLARE_API_TOKEN"}
    done = subprocess.run(["bash", str(INSTALL / "install.sh"), "--dir", str(target), "--answers", str(INSTALL / "answers.example"),
                           "--dry-run"], capture_output=True, text=True, stdin=subprocess.DEVNULL, env=env)
    assert done.returncode == 0, done.stderr
    for n in range(1, 10):
        assert f"==> {n}/9" in done.stdout
    assert "[dry-run] " in done.stdout and "keygen --out" in done.stdout and "farm render" in done.stdout
    assert "terraform" not in re.sub(r".*\[dry-run\].*\n", "", done.stdout)  # nothing ran, Terraform least of all
    assert not target.exists()


def test_the_installation_must_be_outside_the_checkout():
    done = subprocess.run(["bash", str(INSTALL / "install.sh"), "--dir", str(ROOT / "runtime"), "--dry-run"],
                          capture_output=True, text=True, stdin=subprocess.DEVNULL)
    assert done.returncode == 1 and "outside the checkout" in done.stderr


@pytest.mark.parametrize("script", SCRIPTS)
def test_every_script_has_help_and_refuses_unknown_options(script):
    assert "usage:" in subprocess.run(["bash", str(INSTALL / script), "--help"], capture_output=True, text=True).stdout
    done = subprocess.run(["bash", str(INSTALL / script), "--no-such-option"], capture_output=True, text=True)
    assert done.returncode == 1 and "unknown option" in done.stderr


def test_a_plan_that_only_creates_passes_and_one_that_changes_is_refused(tmp_path):
    plan = tmp_path / "plan.json"
    change = lambda address, *actions: {"address": address, "change": {"actions": list(actions)}}  # noqa: E731
    plan.write_text(json.dumps({"resource_changes": [change("a", "create"), change("b", "create"), change("d", "read")]}))
    done = helper("plan-check", plan)
    assert done.returncode == 0 and done.stdout.strip() == "2 create, 1 read"
    plan.write_text(json.dumps({"resource_changes": [change("a", "create"), change("dns.www", "update"),
                                                     change("dns.mail", "delete", "create")]}))
    done = helper("plan-check", plan)
    assert done.returncode == 3 and "update: dns.www" in done.stderr and "delete+create: dns.mail" in done.stderr


def test_answers_are_checked_and_unknown_keys_refused(tmp_path):
    bad = tmp_path / "a"
    bad.write_text("DOMAIN=example.dev\nPASSWORD=x\n")
    assert helper("answers", bad).returncode == 1
    incomplete = tmp_path / "b"
    incomplete.write_text("DOMAIN=example.dev\n")
    done = helper("write-config", incomplete, tmp_path, ROOT)
    assert done.returncode == 1 and "CF_ACCOUNT_ID" in done.stderr and not (tmp_path / "farm.yaml").exists()


def test_the_written_farm_is_valid_and_a_second_run_keeps_it(tmp_path, repo_root):
    from agent_factory.cli import main as factory
    from agent_ops import load_farm

    answers = tmp_path / "install.answers"
    answers.write_text(ANSWERS)
    assert helper("write-config", answers, tmp_path, ROOT).stdout.strip() == "farm.yaml studio.yaml"
    assert factory(["build", str(repo_root / "examples" / "reference-agent.yaml"), "--out", str(tmp_path / "bundles" / "handbook")]) == 0
    farm, deployments = load_farm(tmp_path / "farm.yaml")
    assert farm["services"][0]["name"] == "studio" and deployments[0].pass_env == ["MISTRAL_API_KEY"]
    studio = yaml.safe_load((tmp_path / "studio.yaml").read_text())
    assert studio["users"]["you@example.com"] == {"may": ["calls"], "calls": ["handbook-assistant"]}
    (tmp_path / "farm.yaml").write_text((tmp_path / "farm.yaml").read_text() + "# edited by hand\n")
    assert helper("write-config", answers, tmp_path, ROOT).stdout.strip() == "unchanged"
    assert "# edited by hand" in (tmp_path / "farm.yaml").read_text()


def test_fill_env_generates_takes_and_fakes_but_never_prints_a_value(tmp_path):
    (tmp_path / ".env.example").write_text("# comment\nTUNNEL_TOKEN=\nAGENT_TOKEN_A=\nAGENT_APPROVER_TOKEN_A=\nMISTRAL_API_KEY=\nKEEP=set\n")
    (tmp_path / "farm.json").write_text(json.dumps({"services": []}))
    env = {**os.environ, "MISTRAL_API_KEY": "sk-from-the-environment"}
    done = helper("fill-env", tmp_path, "--fake-edge", env=env)
    assert done.returncode == 0, done.stderr
    values = dict(line.split("=", 1) for line in (tmp_path / ".env").read_text().splitlines() if "=" in line)
    assert values["MISTRAL_API_KEY"] == "sk-from-the-environment" and values["KEEP"] == "set"
    assert len(values["AGENT_TOKEN_A"]) == 64 and values["AGENT_TOKEN_A"] != values["AGENT_APPROVER_TOKEN_A"]
    assert values["TUNNEL_TOKEN"].startswith("fake-")
    assert oct((tmp_path / ".env").stat().st_mode & 0o777) == "0o600"
    assert not any(v in done.stdout + done.stderr for v in values.values() if len(v) > 4)
    assert "MISTRAL_API_KEY: from the environment" in done.stdout
    again = helper("fill-env", tmp_path, "--fake-edge", env=env)  # idempotent: what is set stays
    assert again.returncode == 0 and (tmp_path / ".env").read_text().count("AGENT_TOKEN_A=" + values["AGENT_TOKEN_A"]) == 1


def test_fill_env_says_what_is_still_empty(tmp_path):
    (tmp_path / ".env.example").write_text("SOME_API_KEY=\n")
    (tmp_path / "farm.json").write_text("{}")
    done = helper("fill-env", tmp_path, env={k: v for k, v in os.environ.items() if k != "SOME_API_KEY"})
    assert done.returncode == 4 and "still empty in .env: SOME_API_KEY" in done.stderr


def test_fill_env_adds_what_a_newer_render_needs_and_keeps_what_is_set(tmp_path):
    (tmp_path / ".env").write_text("AGENT_TOKEN_A=old-token-value\nOWN=mine\n")
    (tmp_path / ".env.example").write_text("# caller\nAGENT_TOKEN_A=\n# approver of a\nAGENT_APPROVER_TOKEN_A=\n")
    (tmp_path / "farm.json").write_text("{}")
    done = helper("fill-env", tmp_path)
    assert done.returncode == 0, done.stderr
    text = (tmp_path / ".env").read_text()
    assert text.startswith("AGENT_TOKEN_A=old-token-value\nOWN=mine\n# approver of a\nAGENT_APPROVER_TOKEN_A=")
    assert "# caller" not in text and text.count("AGENT_TOKEN_A=") == 1
    values = dict(line.split("=", 1) for line in text.splitlines() if "=" in line)
    assert len(values["AGENT_APPROVER_TOKEN_A"]) == 64
    assert not any(v in done.stdout + done.stderr for v in values.values())
    assert helper("fill-env", tmp_path).returncode == 0 and (tmp_path / ".env").read_text() == text


@pytest.fixture
def edge():
    """A stand-in for the public hostnames: /signed-out redirects to Access, /open answers without sign-in."""

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/signed-out":
                self.send_response(302)
                self.send_header("Location", "https://example-team.cloudflareaccess.com/cdn-cgi/access/login")
            else:
                self.send_response(200)
            self.end_headers()

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


def test_access_is_verified_from_outside(edge):
    assert helper("probe-access", f"{edge}/signed-out").returncode == 0
    done = helper("probe-access", f"{edge}/signed-out", f"{edge}/open")
    assert done.returncode == 5 and "/open: HTTP 200 without sign-in" in done.stderr


# A command in code: at the start of a code span or line, or after a path, `$ `, `&& `, `| ` or `; `.
COMMAND = re.compile(r"(?:^|`|/bin/|\$ |&& |\| |; )(agent-ops|agent-factory|agent-studio|agent-suite|agent-pipeline) "
                     r"([a-z][a-z-]+)(?: ([a-z][a-z-]+))?", re.MULTILINE)
SCRIPT_FLAG = re.compile(r"install/(install|upgrade|uninstall)\.sh((?: --?[a-z-]+(?: [^\s`-][^\s`]*)?)*)")


def _help(tool: str, *path: str) -> str:
    return subprocess.run([str(Path(sys.executable).parent / tool), *path, "--help"], capture_output=True, text=True).stdout


def _subparser_choices(usage: str) -> set[str]:
    """The subcommands in an argparse usage: `{a,b} ...`, not an option's choices. Python 3.11 and 3.12 wrap
    the long list onto lines of its own, so whitespace is normalised first."""
    found = re.search(r"\{([a-z,-]+)\} \.\.\.", re.sub(r"\s+", " ", usage))
    return set(found.group(1).split(",")) if found else set()


def _subcommands(tool: str, *path: str) -> set[str]:
    return _subparser_choices(_help(tool, *path))


@pytest.mark.parametrize("usage", [
    "usage: x [-h] {build,image} ...\n",                                  # one line (Python 3.13)
    "usage: x [-h]\n         {build,image}\n         ...\n",               # wrapped (Python 3.11, 3.12)
])
def test_subcommands_are_read_from_either_usage_layout(usage):
    assert _subparser_choices(usage) == {"build", "image"}
    assert _subparser_choices("usage: x [--domain {tasks,scope}] spec") == set()  # an option's choices


@pytest.mark.parametrize("guide", GUIDES, ids=lambda p: p.name)
def test_the_guides_name_only_commands_and_options_that_exist(guide):
    """The guides and the skill cannot drift from the tools: every command, and every option given to it, exists."""
    text = guide.read_text(encoding="utf-8")
    problems = []
    if guide.suffix == ".html":  # the printable guides: commands are in <code>, one command per element or per " · "
        snippets = [html.unescape(re.sub(r"<[^>]+>", "", c)) for c in re.findall(r"<code>(.*?)</code>", text, re.S)]
    else:
        snippets = re.findall(r"```[a-z]*\n(.*?)```", text, re.S) + re.findall(r"`([^`\n]+)`", text)
    code = "\n".join(part for snippet in snippets for part in snippet.split(" · "))
    for tool, sub, subsub in set(COMMAND.findall(code)):
        commands = _subcommands(tool)
        if sub not in commands:
            problems.append(f"{tool} {sub}")
        elif subsub and _subcommands(tool, sub) and subsub not in _subcommands(tool, sub):
            problems.append(f"{tool} {sub} {subsub}")
    for line in code.splitlines():  # each --option given to a command must be in that command's --help
        found = COMMAND.search(line)
        if not found or found.group(2) not in _subcommands(found.group(1)):
            continue
        path = [found.group(2)] + ([found.group(3)] if found.group(3) and found.group(3) in _subcommands(found.group(1), found.group(2)) else [])
        usage = _help(found.group(1), *path)
        problems += [f"{found.group(1)} {' '.join(path)} {flag}" for flag in re.findall(r"(?<![\w-])--[a-z][a-z-]*", line[found.end():])
                     if flag not in usage]
    for script, flags in SCRIPT_FLAG.findall(text):
        usage = subprocess.run(["bash", str(INSTALL / f"{script}.sh"), "--help"], capture_output=True, text=True).stdout
        problems += [f"install/{script}.sh {flag}" for flag in re.findall(r"--?[a-z-]+", flags) if flag not in usage]
    assert not problems, f"{guide.name} names what does not exist: {sorted(problems)}"


def test_the_guide_check_catches_a_command_that_does_not_exist(tmp_path, monkeypatch):
    planted = tmp_path / "guide.md"
    planted.write_text("Run `agent-ops farm frobnicate` and then `install/install.sh --no-such-flag`.\n"
                       "Then `agent-factory build agent.yaml --out b/ --no-such-option`.\n"
                       "Prose naming agent-suite on a server is not a command.\n")
    monkeypatch.setattr(sys.modules[__name__], "GUIDES", [planted])
    with pytest.raises(AssertionError, match=r"agent-factory build --no-such-option.*agent-ops farm frobnicate.*install/install.sh --no-such-flag"):
        test_the_guides_name_only_commands_and_options_that_exist(planted)


def test_an_answer_is_data_never_code(tmp_path):
    """The answers reach the shell as NUL-separated pairs read into fixed names; no script uses eval (review of #66)."""
    answers = tmp_path / "a"
    answers.write_text("DOMAIN=$(touch pwned)`touch pwned2`; rm -rf /\n")
    raw = helper("answers", answers).stdout
    pairs = dict(zip(*[iter(raw.split("\0")[:-1])] * 2))
    assert pairs["DOMAIN"] == "$(touch pwned)`touch pwned2`; rm -rf /" and pairs["FARM_NAME"] == "home"
    for script in [*SCRIPTS, "lib.sh"]:
        assert not re.search(r"^\s*eval\b|[;&|]\s*eval\b", (INSTALL / script).read_text(), re.M), script
