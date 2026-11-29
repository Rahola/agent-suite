import json
import threading
from pathlib import Path

import pytest
import yaml

from agent_ops import farm
from agent_factory.cli import main as factory
from agent_ops.cli import main
from agent_runtime import AgentService, serve
from agent_spec import ModelTurn, ScriptedModel

ROOT = Path(__file__).resolve().parents[3]
CF = {"account_id": "0" * 32, "zone_id": "f" * 32, "team_name": "example-team", "allow": ["you@example.com"]}


@pytest.fixture(scope="module")
def bundles(tmp_path_factory):
    base = tmp_path_factory.mktemp("bundles")
    spec = (ROOT / "examples" / "reference-agent.yaml").read_text()
    (base / "second.yaml").write_text(spec.replace("  name: handbook-assistant", "  name: second-assistant", 1))
    assert factory(["build", str(ROOT / "examples" / "reference-agent.yaml"), "--out", str(base / "handbook")]) == 0
    assert factory(["build", str(base / "second.yaml"), "--out", str(base / "second")]) == 0
    return base


def write_farm(tmp_path, bundles, **changes):
    data = {
        "name": "home", "domain": "example.dev", "cloudflare": dict(CF),
        "agents": [
            {"bundle": str(bundles / "handbook"), "hostname": "handbook", "model": "mistral:mistral-small-latest",
             "pass_env": ["MISTRAL_API_KEY"]},
            {"bundle": str(bundles / "second"), "model": "mistral:mistral-small-latest", "pass_env": ["MISTRAL_API_KEY"]},
        ],
    }
    data.update(changes)
    path = tmp_path / "farm.yaml"
    path.write_text(yaml.safe_dump(data))
    return path


def test_render_writes_a_closed_farm(tmp_path, bundles, capsys):
    out = tmp_path / "farm"
    assert main(["farm", "render", str(write_farm(tmp_path, bundles)), "--out", str(out)]) == 0
    assert "https://second-assistant.example.dev" in capsys.readouterr().out

    project = yaml.safe_load((out / "compose.yaml").read_text())
    services = project["services"]
    assert sorted(services) == ["cloudflared", "handbook-assistant", "portal", "second-assistant"]
    for name, service in services.items():
        assert service["read_only"] and service["cap_drop"] == ["ALL"], name
        assert all(port.startswith("127.0.0.1:") for port in service.get("ports", [])), name
    assert services["handbook-assistant"]["ports"] == ["127.0.0.1:8101:8080"]
    assert services["second-assistant"]["environment"]["AGENT_TOKEN"].startswith("${AGENT_TOKEN_SECOND_ASSISTANT:?")
    assert "ports" not in services["portal"] and "ports" not in services["cloudflared"]
    assert services["cloudflared"]["environment"]["TUNNEL_TOKEN"].startswith("${TUNNEL_TOKEN:?")

    main_tf = (out / "cloudflare" / "main.tf").read_text()
    assert '"agents" = "http://portal:8080"' in main_tf
    assert '"handbook" = "http://handbook-assistant:8080"' in main_tf
    assert '"second-assistant" = "http://second-assistant:8080"' in main_tf
    assert 'allowed_emails = ["you@example.com"]' in main_tf
    assert 'source  = "cloudflare/cloudflare"' in main_tf  # otherwise Terraform looks for hashicorp/cloudflare
    assert 'dns_comment    = "agent-factory farm home"' in main_tf  # the module itself names no farm
    module = (out / "cloudflare" / "modules" / "cloudflare-access-tunnel" / "main.tf").read_text()
    assert "required  = true" in module  # cloudflared checks the Access token of every request

    env = (out / ".env.example").read_text()
    assert env.count("MISTRAL_API_KEY=") == 1 and "AGENT_TOKEN_HANDBOOK_ASSISTANT=" in env and "TUNNEL_TOKEN=" in env
    assert (out / ".gitignore").read_text().split() == [".env", "registry/", "portal/", "approvals/"]
    hb = services["handbook-assistant"]  # send_email requires approval (ADR 0018)
    assert hb["environment"]["AGENT_APPROVER_TOKEN"].startswith("${AGENT_APPROVER_TOKEN_HANDBOOK_ASSISTANT:?")
    assert hb["volumes"] == ["./approvals/handbook-assistant:/approvals"]
    assert "AGENT_APPROVER_TOKEN_HANDBOOK_ASSISTANT=" in (out / ".env.example").read_text()
    record = json.loads((out / "agents" / "handbook-assistant" / "deployment.json").read_text())
    assert record["target"] == "farm" and record["platform"]["public_url"] == "https://handbook.example.dev"
    service = (out / "systemd" / "agent-farm-home-check.service").read_text()
    assert f"farm check {out}" in service and f"EnvironmentFile={out}/.env" in service
    assert "OnCalendar=hourly" in (out / "systemd" / "agent-farm-home-check.timer").read_text()
    page = (out / "portal" / "index.html").read_text()
    assert "2 agent(s), 0 verified" in page and "https://handbook.example.dev" in page


def test_ollama_runs_inside_the_farm_without_ports(tmp_path, bundles):
    agents = [{"bundle": str(bundles / "handbook"), "model": "ollama:llama3.2"}]
    farm_file = write_farm(tmp_path, bundles, agents=agents, ollama={"gpu": True})
    settings, deployments = farm.load(farm_file)
    project = farm.compose(settings, deployments)
    ollama, agent = project["services"]["ollama"], project["services"]["handbook-assistant"]
    assert "ports" not in ollama and project["volumes"] == {"ollama": {}}
    assert ollama["deploy"]["resources"]["reservations"]["devices"][0]["capabilities"] == ["gpu"]
    assert agent["environment"]["OLLAMA_HOST"] == "ollama:11434" and agent["depends_on"] == ["ollama"]

    farm_file = write_farm(tmp_path, bundles, agents=agents, ollama={"url": "http://host.docker.internal:11434"})
    project = farm.compose(*farm.load(farm_file))
    assert "ollama" not in project["services"]
    assert project["services"]["handbook-assistant"]["extra_hosts"] == ["host.docker.internal:host-gateway"]


@pytest.mark.parametrize("changes, message", [
    ({"name": "Home"}, "name must be"),
    ({"domain": "localhost"}, "is not a domain name"),
    ({"cloudflare": {**CF, "account_id": "abc"}}, "cloudflare.account_id"),
    ({"cloudflare": {**CF, "allow": []}}, "at least one e-mail address"),
    ({"cloudflare": {**CF, "allow": ["not-an-address"]}}, "is not an e-mail address"),
    ({"portal": {"hostname": "handbook"}}, "already used by the portal"),
    ({"images": {"nginx": "nginx:1"}}, "unknown image 'nginx'"),
    ({"extra": 1}, "unknown setting 'extra'"),
    ({"public_key": "keys/signing.pub"}, "needs an attestation"),
    ({"agents": []}, "list at least one agent"),
    ({"cloudflare": "account"}, "cloudflare must be a mapping"),
    ({"cloudflare": {**CF, "allow": "you@example.com"}}, "allow must be a list"),
    ({"portal": "agents"}, "portal must be a mapping"),
    ({"portal": {"hostname": "Bad_Host"}}, "portal.hostname 'Bad_Host' must be a single DNS label"),
    ({"images": ["caddy"]}, "images must be a mapping"),
    ({"ollama": {"gpu": "yes"}}, "ollama.gpu must be true or false"),
    ({"agents": {"bundle": "x"}}, "agents must be a list"),
    ({"agents": ["dist/handbook"]}, "agents[0] must be a mapping"),
])
def test_invalid_farms(tmp_path, bundles, capsys, changes, message):
    assert main(["farm", "render", str(write_farm(tmp_path, bundles, **changes)), "--out", str(tmp_path / "out")]) == 1
    assert message in capsys.readouterr().err
    assert not (tmp_path / "out").exists()


def test_invalid_agents(tmp_path, bundles, capsys):
    agents = [
        {"bundle": str(bundles / "handbook"), "model": "mistral:x", "port": "abc"},
        {"bundle": str(bundles / "handbook"), "model": "ollama:llama3.2", "port": 9000},
        {"bundle": str(bundles / "second"), "model": "mistral:x", "port": 9000, "hostname": "Bad_Label"},
        {"bundle": str(bundles / "handbook"), "model": "mistral:x"},
        {"bundle": str(bundles / "second")},
    ]
    assert main(["farm", "render", str(write_farm(tmp_path, bundles, agents=agents)), "--out", str(tmp_path / "out")]) == 1
    err = capsys.readouterr().err
    assert "needs an ollama: section" in err and "port 9000 must be unique" in err
    assert "'Bad_Label' must be a single DNS label" in err and "is already in the farm" in err
    assert "agents[0]: port must be a whole number, not 'abc'" in err
    assert "agents[4]: needs bundle and model" in err


@pytest.fixture
def running(bundles):
    servers, ports = [], []
    for name, token in (("handbook", "tok-a"), ("second", "tok-b")):
        model = ScriptedModel(lambda m: ModelTurn(text="ok"))
        model.name = "mistral:mistral-small-latest"
        server = serve(AgentService(bundles / name, model, token=token), port=0, host="127.0.0.1")
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        ports.append(server.server_address[1])
    yield ports
    for server in servers:
        server.shutdown()


def test_check_records_each_agent_and_refreshes_the_portal(tmp_path, bundles, running, monkeypatch, capsys):
    farm_file = write_farm(tmp_path, bundles)
    data = yaml.safe_load(farm_file.read_text())
    for agent, port in zip(data["agents"], running):
        agent["port"] = port
    farm_file.write_text(yaml.safe_dump(data))
    out = tmp_path / "farm"
    assert main(["farm", "render", str(farm_file), "--out", str(out)]) == 0

    monkeypatch.setenv("AGENT_TOKEN_HANDBOOK_ASSISTANT", "tok-a")
    monkeypatch.setenv("AGENT_TOKEN_SECOND_ASSISTANT", "tok-b")
    capsys.readouterr()
    assert main(["farm", "check", str(out)]) == 0
    assert capsys.readouterr().out.count("verified") == 2
    page = (out / "portal" / "index.html").read_text()
    assert "2 agent(s), 2 verified" in page and "https://second-assistant.example.dev" in page

    monkeypatch.setenv("AGENT_TOKEN_SECOND_ASSISTANT", "wrong")
    assert main(["farm", "check", str(out)]) == 1
    assert "wrong or missing token" in capsys.readouterr().out
    assert "2 agent(s), 1 verified" in (out / "portal" / "index.html").read_text()

    monkeypatch.setenv("AGENT_TOKEN", "tok-a")  # smoke reads a farm deployment's local address itself
    assert factory(["smoke", str(out / "agents" / "handbook-assistant")]) == 0


def test_check_refuses_a_directory_that_is_not_a_farm(tmp_path, capsys):
    assert main(["farm", "check", str(tmp_path)]) == 1
    assert "is not a rendered farm" in capsys.readouterr().err


def test_tool_servers_run_inside_the_farm_and_are_wired_to_the_agent(tmp_path, bundles):
    script = tmp_path / "site_server.py"
    script.write_text("print('server')\n")
    servers = [{"name": "site", "script": str(script), "env": {"ALLOWED_HOST": "microservices.io"}, "pass_env": ["SITE_KEY"]}]
    agents = [{"bundle": str(bundles / "handbook"), "model": "mistral:mistral-small-latest", "pass_env": ["MISTRAL_API_KEY"],
               "tool_servers": {"SITE_MCP_URL": "site"}}]
    out = tmp_path / "farm"
    assert main(["farm", "render", str(write_farm(tmp_path, bundles, agents=agents, tool_servers=servers)), "--out", str(out)]) == 0
    project = yaml.safe_load((out / "compose.yaml").read_text())
    site, agent = project["services"]["site"], project["services"]["handbook-assistant"]
    assert "ports" not in site and site["read_only"] and site["cap_drop"] == ["ALL"] and site["user"] == "10001:10001"
    assert site["volumes"] == ["./tools/site.py:/tools/server.py:ro"] and (out / "tools" / "site.py").read_text() == "print('server')\n"
    assert site["environment"]["ALLOWED_HOST"] == "microservices.io" and site["environment"]["HOST"] == "0.0.0.0"
    assert site["environment"]["SITE_KEY"].startswith("${SITE_KEY:?")  # a credential is named, never written down
    assert agent["environment"]["SITE_MCP_URL"] == "http://site:8765/mcp"
    assert agent["depends_on"] == {"site": {"condition": "service_healthy"}}
    assert "SITE_KEY=" in (out / ".env.example").read_text()
    assert "http://site:" not in (out / "cloudflare" / "main.tf").read_text()  # a tool server gets no public route


@pytest.mark.parametrize("servers, agent_tools, message", [
    ([{"name": "site", "script": "missing.py"}], {}, "existing script"),
    ([{"name": "Site", "script": "x.py"}], {}, "needs a name"),
    ([{"name": "portal", "script": "x.py"}], {}, "already used"),
    ([{"name": "site", "script": "x.py", "env": {"lower": "x"}}], {}, "env maps NAMES"),
    ([{"name": "site", "script": "x.py", "extra": 1}], {}, "unknown extra"),
    ([{"name": "site", "script": "x.py"}], {"SITE_MCP_URL": "nope"}, "a tool server of the farm"),
    ([{"name": "site", "script": "x.py"}], {"lower": "site"}, "environment variable name"),
])
def test_invalid_tool_servers(tmp_path, bundles, capsys, servers, agent_tools, message):
    (tmp_path / "x.py").write_text("")
    agents = [{"bundle": str(bundles / "handbook"), "model": "mistral:mistral-small-latest", "tool_servers": agent_tools}]
    assert main(["farm", "render", str(write_farm(tmp_path, bundles, agents=agents, tool_servers=servers)), "--out", str(tmp_path / "f")]) == 1
    assert message in capsys.readouterr().err


def test_the_studio_shorthand_gets_its_own_access_application_and_no_ports(tmp_path, bundles, capsys):
    """ADR 0019: the web UI behind its own Access application, reading the farm read-only (``studio:``, ADR 0020 S6)."""
    out = tmp_path / "farm"
    farm_file = write_farm(tmp_path, bundles, studio={"hostname": "studio", "pass_env": ["STUDIO_KEY_YOU"]})
    assert main(["farm", "render", str(farm_file), "--out", str(out)]) == 0
    studio = yaml.safe_load((out / "compose.yaml").read_text())["services"]["studio"]
    assert "ports" not in studio and studio["read_only"] and studio["cap_drop"] == ["ALL"] and studio["user"] == "10001:10001"
    assert studio["volumes"] == ["./farm.json:/farm/farm.json:ro", "./registry:/farm/registry:ro", "./studio:/studio"]
    env = studio["environment"]
    assert env["STUDIO_ACCESS_TEAM"] == CF["team_name"] and env["STUDIO_ORIGIN"] == "https://studio.example.dev"
    assert env["STUDIO_ACCESS_AUD"].startswith("${STUDIO_ACCESS_AUD:?")
    assert env["AGENT_TOKEN_SECOND_ASSISTANT"].startswith("${AGENT_TOKEN_SECOND_ASSISTANT:?")
    assert env["AGENT_APPROVER_TOKEN_HANDBOOK_ASSISTANT"].startswith("${AGENT_APPROVER_TOKEN_HANDBOOK_ASSISTANT:?")  # send_email
    assert env["STUDIO_KEY_YOU"].startswith("${STUDIO_KEY_YOU:?") and "studio/keys/" in (out / ".gitignore").read_text()
    main_tf = (out / "cloudflare" / "main.tf").read_text()
    assert '"studio" = "http://studio:8080"' in main_tf
    assert 'output "studio_aud"' in main_tf and 'module.tunnel.aud_tags["studio"]' in main_tf
    assert "STUDIO_ACCESS_AUD=" in (out / ".env.example").read_text()


@pytest.mark.parametrize("studio, message", [({"hostname": "agents"}, "already used by the portal"),
                                             ({"hostname": "Bad_Label"}, "single DNS label"),
                                             ({"port": 1}, "unknown setting 'port'"),
                                             ({"pass_env": ["lower"]}, "studio.pass_env must list")])
def test_a_wrong_studio_block_is_refused(tmp_path, bundles, capsys, studio, message):
    assert main(["farm", "render", str(write_farm(tmp_path, bundles, studio=studio)), "--out", str(tmp_path / "f")]) == 1
    assert message in capsys.readouterr().err



WIKI = {"name": "wiki", "image": "wiki:1.0", "hostname": "docs", "port": 3000, "env": {"WIKI_MODE": "read"},
        "pass_env": ["WIKI_DB_PASSWORD"], "volumes": ["./wiki:/data", "./farm.json:/farm.json:ro"],
        "identity": {"team_env": "WIKI_TEAM", "audience_env": "WIKI_AUD", "origin_env": "WIKI_ORIGIN"},
        "gitignore": ["wiki/"]}


def test_a_generic_service_is_published_behind_sign_in_with_what_it_asked_for(tmp_path, bundles):
    """ADR 0020 S6: any web service, declared under services:, gets a route, an Access application and no ports."""
    out = tmp_path / "farm"
    assert main(["farm", "render", str(write_farm(tmp_path, bundles, services=[WIKI])), "--out", str(out)]) == 0
    services = yaml.safe_load((out / "compose.yaml").read_text())["services"]
    wiki = services["wiki"]
    assert "ports" not in wiki and wiki["read_only"] and wiki["user"] == "10001:10001" and wiki["image"] == "wiki:1.0"
    assert wiki["volumes"] == WIKI["volumes"]
    env = wiki["environment"]
    assert env["WIKI_MODE"] == "read" and env["WIKI_DB_PASSWORD"].startswith("${WIKI_DB_PASSWORD:?")
    assert env["WIKI_TEAM"] == CF["team_name"] and env["WIKI_ORIGIN"] == "https://docs.example.dev"
    assert env["WIKI_AUD"].startswith("${WIKI_AUD:?") and "output -raw wiki_aud" in env["WIKI_AUD"]
    assert not any(k.startswith("AGENT_TOKEN") for k in env)  # agent_tokens was not asked for
    assert "wiki" in services["cloudflared"]["depends_on"]
    main_tf = (out / "cloudflare" / "main.tf").read_text()
    assert '"docs" = "http://wiki:3000"' in main_tf and 'output "wiki_aud"' in main_tf
    assert "WIKI_AUD=" in (out / ".env.example").read_text() and "WIKI_DB_PASSWORD=" in (out / ".env.example").read_text()
    assert "wiki/" in (out / ".gitignore").read_text().split()


@pytest.mark.parametrize("change, message", [
    ({"name": "portal"}, "the name 'portal' is already used"),
    ({"hostname": "agents"}, "hostname 'agents' is already used by the portal"),
    ({"volumes": ["/etc:/etc"]}, "volumes must be ./path-in-the-farm"),
    ({"volumes": ["./../up:/up"]}, "volumes must be ./path-in-the-farm"),
    ({"identity": {"team_env": "T"}}, "identity needs team_env, audience_env, origin_env"),
    ({"ports": ["80:80"]}, "unknown setting 'ports'"),
    ({"image": None}, "needs an image"),
])
def test_a_wrong_service_is_refused(tmp_path, bundles, capsys, change, message):
    service = {k: v for k, v in {**WIKI, **change}.items() if v is not None}
    assert main(["farm", "render", str(write_farm(tmp_path, bundles, services=[service])), "--out", str(tmp_path / "f")]) == 1
    assert message in capsys.readouterr().err
