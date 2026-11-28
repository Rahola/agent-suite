import json
import threading

import pytest

from agent_factory.cli import main
from agent_runtime.server import AgentService, serve
from agent_spec import ModelTurn, ScriptedModel


@pytest.fixture
def bundle(tmp_path, repo_root, capsys):
    out = tmp_path / "bundle"
    assert main(["build", str(repo_root / "examples" / "reference-agent.yaml"), "--out", str(out),
                 "--policy", str(repo_root / "examples" / "org-policy.yaml")]) == 0
    capsys.readouterr()
    return out


def deploy(bundle, tmp_path, capsys, *extra):
    out = tmp_path / "deploy"
    code = main(["deploy", str(bundle), "--target", "compose", "--out", str(out), "--model", "mistral:mistral-small-latest", *extra])
    return code, out, capsys.readouterr()


def running(bundle, *, test_mode=False, model="mistral:mistral-small-latest", token="tok"):
    fake = None
    if model:
        fake = ScriptedModel(lambda messages: ModelTurn(text="an answer"))
        fake.name = model
    server = serve(AgentService(bundle, fake, test_mode=test_mode, token=token), port=0, host="127.0.0.1")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}"


def test_compose_deployment_is_locked_down(bundle, tmp_path, capsys):
    code, out, io = deploy(bundle, tmp_path, capsys, "--pass-env", "MISTRAL_API_KEY", "--port", "9000")
    assert code == 0 and "warning" not in io.out
    compose = json.loads("\n".join(line for line in (out / "compose.yaml").read_text().splitlines() if not line.startswith("#")))
    agent = compose["services"]["agent"]
    assert agent["image"] == "handbook-assistant:0.1.0" and agent["ports"] == ["127.0.0.1:9000:8080"]
    assert agent["read_only"] is True and agent["cap_drop"] == ["ALL"] and agent["user"] == "10001:10001"
    assert agent["security_opt"] == ["no-new-privileges:true"]
    env = agent["environment"]
    assert env["AGENT_MODEL"] == "mistral:mistral-small-latest" and "AGENT_TEST_MODE" not in env
    assert env["AGENT_TOKEN"].startswith("${AGENT_TOKEN:?") and env["MISTRAL_API_KEY"].startswith("${MISTRAL_API_KEY:?")
    assert "MISTRAL_API_KEY=" in (out / ".env.example").read_text() and (out / ".gitignore").read_text() == ".env\napprovals/\n"
    # send_email requires approval: its calls are held, kept in ./approvals, and approved with a separate token (ADR 0018)
    assert env["AGENT_APPROVER_TOKEN"].startswith("${AGENT_APPROVER_TOKEN:?") and env["AGENT_APPROVALS_DIR"] == "/approvals"
    assert agent["volumes"] == ["./approvals:/approvals"] and "AGENT_APPROVER_TOKEN=" in (out / ".env.example").read_text()

    record = json.loads((out / "deployment.json").read_text())
    manifest = json.loads((bundle / "bundle.json").read_text())
    assert record["bundle_digest"] == manifest["digest"] and record["target"] == "compose" and record["require_token"] is True


def test_exposure_warnings(bundle, tmp_path, capsys):
    code, _, io = deploy(bundle, tmp_path, capsys, "--bind", "0.0.0.0", "--no-token")
    assert code == 0 and "published beyond this machine" in io.out and "no token required" in io.out


@pytest.mark.parametrize("extra, message", [
    (["--pass-env", "BAD NAME"], "not a valid environment variable name"),
    (["--image", "x y"], "not a valid image reference"),
    (["--port", "70000"], "out of range"),
    (["--bind", "localhost; rm -rf /"], "not an IP address"),
])
def test_deploy_validates_its_input(bundle, tmp_path, capsys, extra, message):
    code, out, io = deploy(bundle, tmp_path, capsys, *extra)
    assert code == 1 and message in io.err and not out.exists()


def test_model_reference_is_validated(bundle, tmp_path, capsys):
    out = tmp_path / "d"
    assert main(["deploy", str(bundle), "--target", "compose", "--out", str(out), "--model", "x\ny"]) == 1
    assert "not a valid 'profile:model'" in capsys.readouterr().err


def test_deploy_refuses_a_tampered_bundle(bundle, tmp_path, capsys):
    (bundle / "agent.yaml").write_text("changed")
    code, out, io = deploy(bundle, tmp_path, capsys)
    assert code == 1 and "cannot be deployed" in io.err and not out.exists()


def test_smoke_passes_for_the_right_deployment(bundle, tmp_path, capsys, monkeypatch):
    _, out, _ = deploy(bundle, tmp_path, capsys)
    server, url = running(bundle)
    monkeypatch.setenv("AGENT_TOKEN", "tok")
    try:
        assert main(["smoke", str(out), "--url", url]) == 0
        assert "from the tested bundle" in capsys.readouterr().out
        assert main(["smoke", str(out / "deployment.json"), "--url", url, "--task", "ping"]) == 0
        assert "smoke task answered" in capsys.readouterr().out
        monkeypatch.setenv("AGENT_TOKEN", "wrong")
        assert main(["smoke", str(out), "--url", url]) == 1
        assert "wrong or missing token" in capsys.readouterr().out
    finally:
        server.shutdown()


def test_smoke_catches_test_mode_and_missing_model(bundle, tmp_path, capsys, monkeypatch):
    _, out, _ = deploy(bundle, tmp_path, capsys)
    monkeypatch.setenv("AGENT_TOKEN", "tok")
    server, url = running(bundle, test_mode=True, model=None)
    try:
        assert main(["smoke", str(out), "--url", url]) == 1
        text = capsys.readouterr().out
        assert "test mode is ON" in text and "no model is configured" in text
    finally:
        server.shutdown()


def test_smoke_catches_a_different_bundle_model_and_open_access(bundle, tmp_path, capsys, monkeypatch, repo_root):
    _, out, _ = deploy(bundle, tmp_path, capsys)
    other = tmp_path / "other"
    main(["build", str(repo_root / "examples" / "reference-agent.yaml"), "--out", str(other)])
    capsys.readouterr()
    monkeypatch.delenv("AGENT_TOKEN", raising=False)
    server, url = running(other, model="ollama:llama3.2", token="")
    try:
        assert main(["smoke", str(out), "--url", url]) == 1
        text = capsys.readouterr().out
        assert "was built and tested" in text and "runs model 'ollama:llama3.2'" in text
        assert "answers without a token although one is required" in text
    finally:
        server.shutdown()


def test_smoke_unreachable(bundle, tmp_path, capsys):
    _, out, _ = deploy(bundle, tmp_path, capsys)
    assert main(["smoke", str(out), "--url", "http://127.0.0.1:9"]) == 1
    assert "cannot reach" in capsys.readouterr().out
