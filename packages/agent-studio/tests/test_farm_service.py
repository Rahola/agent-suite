"""The studio as a generic farm service (ADR 0020 S6)."""

import yaml

from agent_ops import load_farm
from agent_studio.cli import farm_service, main

CF = {"account_id": "0" * 32, "zone_id": "f" * 32, "team_name": "example-team", "allow": ["you@example.com"]}


def farm_file(tmp_path, repo_root, **section):
    bundle = tmp_path / "bundle"
    from agent_factory.cli import main as factory

    assert factory(["build", str(repo_root / "examples" / "reference-agent.yaml"), "--out", str(bundle)]) == 0
    path = tmp_path / "farm.yaml"
    path.write_text(yaml.safe_dump({"name": "home", "domain": "example.dev", "cloudflare": CF,
                                    "agents": [{"bundle": str(bundle), "model": "fake:m"}], **section}))
    return path


def test_the_farm_s_studio_shorthand_is_the_studio_s_own_entry(tmp_path, repo_root):
    farm, _ = load_farm(farm_file(tmp_path, repo_root, studio={"hostname": "ui", "pass_env": ["KEY_PATH"]}))
    assert farm["services"] == [farm_service("ui", ["KEY_PATH"])]


def test_the_printed_entry_is_valid_in_a_farm_file(tmp_path, repo_root, capsys):
    assert main(["farm-service", "--hostname", "ui", "--pass-env", "KEY_PATH"]) == 0
    printed = yaml.safe_load(capsys.readouterr().out)
    farm, _ = load_farm(farm_file(tmp_path, repo_root, **printed))
    assert farm["services"] == [farm_service("ui", ["KEY_PATH"])]
