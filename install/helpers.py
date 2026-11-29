"""The installer's helpers (issue #59), kept out of the shell so that secrets never pass through argv or logs.

    write-config  ANSWERS DIR SRC     farm.yaml and studio.yaml from the answers, unless they exist
    plan-check    PLAN.json           refuse a Terraform plan that changes or deletes anything
    fill-env      FARM_DIR [--fake-edge]
                                      fill .env: generated tokens, the edge's outputs, typed-in credentials
    probe-access  URL...              every URL must ask for sign-in, from outside, before showing anything
    answers       ANSWERS             print the answers as NUL-separated KEY, value pairs (non-secret values only)

Runs with the installation's Python, isolated (``python -I``). Standard library and PyYAML only.
"""

from __future__ import annotations

import getpass
import json
import os
import re
import secrets
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

NAME = re.compile(r"^[A-Z][A-Z0-9_]*$")
KEYS = {  # non-secret answers, with their defaults; an answers file sets them as KEY=value
    "FARM_NAME": "home", "DOMAIN": "", "CF_ACCOUNT_ID": "", "CF_ZONE_ID": "", "CF_TEAM": "", "ALLOW": "",
    "PORTAL_HOSTNAME": "agents", "AGENT_HOSTNAME": "handbook", "MODEL": "mistral:mistral-small-latest",
    "OLLAMA": "", "STUDIO": "yes", "STUDIO_HOSTNAME": "studio",
}
API_KEYS = {"mistral": "MISTRAL_API_KEY", "anthropic": "ANTHROPIC_API_KEY", "openai": "OPENAI_API_KEY"}
GENERATED = re.compile(r"^AGENT_(APPROVER_)?TOKEN_[A-Z0-9_]+$")  # bearer tokens the farm makes for itself


def read_answers(path: Path) -> dict[str, str]:
    answers = dict(KEYS)
    if path.is_file():
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            key, sep, value = line.partition("=")
            if not sep or key.strip() not in KEYS:
                sys.exit(f"{path}:{n}: expected one of {', '.join(KEYS)} as KEY=value")
            answers[key.strip()] = value.strip()
    return answers


def check_answers(a: dict[str, str]) -> list[str]:
    problems = []
    if not re.match(r"^[a-z][a-z0-9-]{0,30}[a-z0-9]$", a["FARM_NAME"]):
        problems.append("FARM_NAME: 2-32 lowercase letters, digits or hyphens")
    if not re.match(r"^([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$", a["DOMAIN"]):
        problems.append("DOMAIN: a domain active in your Cloudflare account, e.g. example.dev")
    for key in ("CF_ACCOUNT_ID", "CF_ZONE_ID"):
        if not re.match(r"^[0-9a-f]{32}$", a[key]):
            problems.append(f"{key}: the 32-character id from the Cloudflare dashboard")
    if not re.match(r"^[a-z0-9][a-z0-9-]*$", a["CF_TEAM"]):
        problems.append("CF_TEAM: the Zero Trust team name (<team>.cloudflareaccess.com)")
    emails = [e.strip() for e in a["ALLOW"].split(",") if e.strip()]
    if not emails or not all(re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", e) for e in emails):
        problems.append("ALLOW: comma-separated e-mail addresses that may sign in")
    if ":" not in a["MODEL"]:
        problems.append("MODEL: profile:model, e.g. mistral:mistral-small-latest or ollama:llama3.2")
    if a["MODEL"].startswith("ollama:") and a["OLLAMA"] not in ("inside", "gpu") and not a["OLLAMA"].startswith("http"):
        problems.append("OLLAMA: inside, gpu, or the URL of Ollama on the host (http://host.docker.internal:11434)")
    if a["STUDIO"] not in ("yes", "no"):
        problems.append("STUDIO: yes or no")
    return problems


def cmd_answers(path: str) -> None:
    """KEY and value pairs, each ended by NUL, for the shell to read without eval (a value cannot hold NUL)."""
    for key, value in read_answers(Path(path)).items():
        sys.stdout.write(f"{key}\0{value}\0")


def cmd_write_config(answers_path: str, directory: str, src: str) -> None:
    import yaml

    a, out = read_answers(Path(answers_path)), Path(directory)
    problems = check_answers(a)
    if problems:
        sys.exit("the answers are not complete:\n  " + "\n  ".join(problems))
    emails = [e.strip() for e in a["ALLOW"].split(",") if e.strip()]
    provider = a["MODEL"].split(":", 1)[0]
    agent = {"bundle": "bundles/handbook", "hostname": a["AGENT_HOSTNAME"], "model": a["MODEL"]}
    if provider in API_KEYS:
        agent["pass_env"] = [API_KEYS[provider]]
    farm = {
        "name": a["FARM_NAME"], "domain": a["DOMAIN"],
        "cloudflare": {"account_id": a["CF_ACCOUNT_ID"], "zone_id": a["CF_ZONE_ID"], "team_name": a["CF_TEAM"], "allow": emails},
        "portal": {"hostname": a["PORTAL_HOSTNAME"], "title": "Agents"},
    }
    if provider == "ollama":
        farm["ollama"] = {"url": a["OLLAMA"]} if a["OLLAMA"].startswith("http") else {"gpu": a["OLLAMA"] == "gpu"}
    if a["STUDIO"] == "yes":
        farm["studio"] = {"hostname": a["STUDIO_HOSTNAME"]}
    farm["agents"] = [agent]
    written = []
    if not (out / "farm.yaml").exists():
        header = ("# Written by agent-suite's install.sh from your answers (install.answers). Nothing here is secret;\n"
                  f"# tokens and keys go to farm/.env, by name. Reference: {src}/examples/farm.example.yaml\n")
        (out / "farm.yaml").write_text(header + yaml.safe_dump(farm, sort_keys=False), encoding="utf-8")
        written.append("farm.yaml")
    if a["STUDIO"] == "yes" and not (out / "studio.yaml").exists():
        studio = {"users": {e: {"may": ["calls"], "calls": ["handbook-assistant"]} for e in emails}}
        header = ("# agent-studio's configuration (ADR 0019), written by install.sh: every allowed user may use the agents\n"
                  "# and decide held tool calls. To turn on Build and Define, follow docs/studio-build-and-define.md\n"
                  f"# with {src}/examples/studio.installed.yaml.\n")
        (out / "studio.yaml").write_text(header + yaml.safe_dump(studio, sort_keys=False), encoding="utf-8")
        written.append("studio.yaml")
    print(" ".join(written) if written else "unchanged")


def cmd_plan_check(plan_json: str) -> None:
    """A first apply may only create. Anything else means a name collides with something that exists."""
    plan = json.loads(Path(plan_json).read_text(encoding="utf-8"))
    counts: dict[str, int] = {}
    other = []
    for change in plan.get("resource_changes", []):
        actions = change["change"]["actions"]
        key = "+".join(actions)
        counts[key] = counts.get(key, 0) + 1
        if not set(actions) <= {"create", "read", "no-op"}:
            other.append(f"{key}: {change['address']}")
    print(", ".join(f"{n} {k}" for k, n in sorted(counts.items())) or "no changes")
    if other:
        print("the plan changes or deletes what exists; do not apply it:\n  " + "\n  ".join(other), file=sys.stderr)
        sys.exit(3)


def _terraform_output(tf_dir: Path, name: str) -> str:
    done = subprocess.run(["terraform", f"-chdir={tf_dir}", "output", "-raw", name], capture_output=True, text=True)
    return done.stdout.strip() if done.returncode == 0 else ""


def cmd_fill_env(farm_dir: str, fake_edge: bool) -> None:
    """Fill the empty NAME= lines of .env. Values are never printed; only where each came from."""
    farm = Path(farm_dir)
    env_path, example = farm / ".env", farm / ".env.example"
    lines = (env_path if env_path.exists() else example).read_text(encoding="utf-8").splitlines()
    if env_path.exists():
        lines += _new_names(lines, example.read_text(encoding="utf-8").splitlines())
    values: dict[str, str] = {}
    for line in lines:
        key, sep, value = line.partition("=")
        if sep and NAME.match(key) and value:
            values[key] = value
    missing = []
    for i, line in enumerate(lines):
        key, sep, value = line.partition("=")
        if not sep or not NAME.match(key) or value:
            continue
        source = ""
        if GENERATED.match(key):
            value, source = secrets.token_hex(32), "generated"
        elif key == "TUNNEL_TOKEN" or key.endswith("_ACCESS_AUD"):
            if fake_edge:
                value, source = "fake-" + secrets.token_hex(8), "fake edge"
            else:
                output = "tunnel_token" if key == "TUNNEL_TOKEN" else _aud_output(farm, key)
                value, source = _terraform_output(farm / "cloudflare", output), f"terraform output {output}"
        elif os.environ.get(key):
            value, source = os.environ[key], "from the environment"
        elif sys.stdin.isatty():
            value, source = getpass.getpass(f"    {key} (not shown): ").strip(), "typed in"
        if value:
            lines[i] = f"{key}={value}"
            print(f"    {key}: {source}")
        else:
            missing.append(key)
    tmp = env_path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")
    os.replace(tmp, env_path)
    os.chmod(env_path, 0o600)
    if missing:
        print("still empty in .env: " + ", ".join(missing), file=sys.stderr)
        sys.exit(4)


def _new_names(lines: list[str], example: list[str]) -> list[str]:
    """The lines of .env.example, each with its comments, whose names .env lacks: a newer render may need more."""
    have = {key for key, sep, _ in (line.partition("=") for line in lines) if sep}
    added: list[str] = []
    comments: list[str] = []
    for line in example:
        if line.startswith("#"):
            comments.append(line)
            continue
        key, sep, _ = line.partition("=")
        if sep and NAME.match(key) and key not in have:
            added += [*comments, line]
        comments = []
    return added


def _aud_output(farm: Path, env_name: str) -> str:
    """The Terraform output holding the audience tag a service reads as ``env_name`` (see the farm's services)."""
    rendered = json.loads((farm / "farm.json").read_text(encoding="utf-8"))
    for service in rendered.get("services", []):
        if (service.get("identity") or {}).get("audience_env") == env_name:
            return service["name"].replace("-", "_") + "_aud"
    return "studio_aud"


def cmd_probe_access(urls: list[str]) -> None:
    """From outside, with no cookie: Access must answer with a redirect to its sign-in, or refuse."""

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None

    opener = urllib.request.build_opener(NoRedirect)
    bad = []
    for url in urls:
        try:
            response = opener.open(urllib.request.Request(url, method="GET"), timeout=20)
            status, location = response.status, response.headers.get("Location", "")
        except urllib.error.HTTPError as exc:
            status, location = exc.code, exc.headers.get("Location", "") if exc.headers else ""
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            bad.append(f"{url}: not reachable ({getattr(exc, 'reason', exc)})")
            continue
        signed_out = (status in (302, 303) and "cloudflareaccess.com" in location) or status in (401, 403)
        print(f"    {url}: HTTP {status}" + (" -> Access sign-in" if signed_out else ""))
        if not signed_out:
            bad.append(f"{url}: HTTP {status} without sign-in")
    if bad:
        print("not behind Access:\n  " + "\n  ".join(bad), file=sys.stderr)
        sys.exit(5)


def main(argv: list[str]) -> None:
    if not argv:
        sys.exit(__doc__)
    command, rest = argv[0], argv[1:]
    if command == "answers" and len(rest) == 1:
        cmd_answers(rest[0])
    elif command == "write-config" and len(rest) == 3:
        cmd_write_config(*rest)
    elif command == "plan-check" and len(rest) == 1:
        cmd_plan_check(rest[0])
    elif command == "fill-env" and rest:
        cmd_fill_env(rest[0], "--fake-edge" in rest[1:])
    elif command == "probe-access" and rest:
        cmd_probe_access(rest)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
