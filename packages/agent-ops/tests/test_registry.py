import json
import threading

import pytest

from agent_ops import registry
from agent_factory.cli import main as factory
from agent_ops.cli import main
from agent_runtime import AgentService, serve
from agent_spec import ModelTurn, ScriptedModel


@pytest.fixture
def deployment(tmp_path, repo_root, capsys):
    bundle, out = tmp_path / "bundle", tmp_path / "deploy"
    assert factory(["build", str(repo_root / "examples" / "reference-agent.yaml"), "--out", str(bundle)]) == 0
    assert factory(["deploy", str(bundle), "--target", "compose", "--out", str(out), "--model", "fake:m"]) == 0
    capsys.readouterr()
    return bundle, out


@pytest.fixture
def running(deployment):
    bundle, _ = deployment
    model = ScriptedModel(lambda m: ModelTurn(text="ok"))
    model.name = "fake:m"
    server = serve(AgentService(bundle, model, token="tok"), port=0, host="127.0.0.1")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


def test_add_verified_and_failed(deployment, running, tmp_path, monkeypatch, capsys):
    _, out = deployment
    reg = tmp_path / "registry"
    monkeypatch.setenv("AGENT_TOKEN", "tok")
    assert main(["registry", "add", str(out), "--registry", str(reg), "--url", running]) == 0
    entry = json.loads((reg / "agents" / "handbook-assistant@compose.json").read_text())
    assert entry["status"]["state"] == "verified" and entry["card"]["tools"][2] == {"name": "send_email", "requires_approval": True}
    assert entry["url"] == running and entry["policy"] is None
    from agent_spec import RegistryEntry

    RegistryEntry.model_validate(entry)  # the contract readers rely on (agent_spec.records)

    monkeypatch.setenv("AGENT_TOKEN", "wrong")
    assert main(["registry", "add", str(out), "--registry", str(reg), "--url", running]) == 1
    assert "wrong or missing token" in capsys.readouterr().out
    assert registry.entries(reg)[0]["status"]["state"] == "failed"


def test_no_check_list_and_remove(deployment, tmp_path, capsys):
    _, out = deployment
    reg = tmp_path / "registry"
    assert main(["registry", "add", str(out), "--registry", str(reg), "--no-check"]) == 0
    entry = registry.entries(reg)[0]
    assert entry["status"] == {"state": "unverified", "checked": None, "problems": []}
    assert entry["url"] == "http://127.0.0.1:8080"
    capsys.readouterr()
    assert main(["registry", "list", "--registry", str(reg)]) == 0
    assert "handbook-assistant" in capsys.readouterr().out
    assert main(["registry", "remove", "handbook-assistant", "--registry", str(reg), "--target", "cloudrun"]) == 1
    assert main(["registry", "remove", "handbook-assistant", "--registry", str(reg)]) == 0
    assert registry.entries(reg) == []


def test_portal_escapes_everything(deployment, tmp_path, capsys):
    _, out = deployment
    record = json.loads((out / "deployment.json").read_text())
    record["card"]["description"] = '<script>alert("x")</script>'
    record["card"]["out_of_scope"] = ["<img src=x onerror=alert(1)>"]
    record["card"]["gate"]["domains"] = {"<b>x</b>": {"passed": "<img src=y>", "runs": "<i>"}}
    record["card"]["budgets"] = {"<u>k</u>": "<s>v</s>"}
    (out / "deployment.json").write_text(json.dumps(record))
    reg, page = tmp_path / "registry", tmp_path / "portal" / "index.html"
    main(["registry", "add", str(out), "--registry", str(reg), "--no-check"])
    assert main(["registry", "portal", "--registry", str(reg), "--out", str(page), "--title", "A & B"]) == 0
    text = page.read_text()
    assert "<script>" not in text and "<img" not in text
    for tag in ("<b>", "<i>", "<u>", "<s>"):
        assert tag not in text
    assert "&lt;script&gt;" in text and "<title>A &amp; B</title>" in text
    assert "1 agent(s), 0 verified" in text and "compose · version 0.1.0" in text


def test_invalid_records_are_refused(tmp_path, monkeypatch):
    bad = tmp_path / "deployment.json"
    bad.write_text(json.dumps({"name": "../escape", "target": "compose"}))
    with pytest.raises(Exception, match="invalid agent name"):
        registry.add(bad, tmp_path / "registry")
    bad.write_text(json.dumps({"name": "ok", "target": "../x", "bind": "127.0.0.1", "port": 1}))
    monkeypatch.setattr(registry, "smoke", lambda *a: pytest.fail("checked a deployment with an invalid target"))
    with pytest.raises(Exception, match="invalid target"):
        registry.add(bad, tmp_path / "registry", url="http://127.0.0.1:1")
    (tmp_path / "registry" / "agents").mkdir(parents=True)
    (tmp_path / "registry" / "agents" / "x@compose.json").write_text('{"format": "other"}')
    with pytest.raises(Exception, match="not a registry entry"):
        registry.entries(tmp_path / "registry")
