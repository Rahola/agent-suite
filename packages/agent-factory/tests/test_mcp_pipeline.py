"""The whole pipeline with tools served over MCP: catalog -> build -> serve -> gate, harness and behaviour."""

import json
import os
import socket
import subprocess
import sys
import threading
import time

import pytest
import yaml

from agent_factory.cli import main
from agent_runtime.mcp_tools import close_all
from agent_runtime.server import AgentService, serve
from agent_spec import ModelTurn, ScriptedModel, ToolCall, load_manifest
from agent_testsuite.cli import main as suite_main


@pytest.fixture
def mcp_service(repo_root, tmp_path, monkeypatch):
    """examples/mcp/docs_server.py as an HTTP service, with a log of the calls that reach it."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    log = tmp_path / "calls.log"
    env = {**os.environ, "NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1", "DOCS_SERVER_LOG": str(log)}
    process = subprocess.Popen([sys.executable, str(repo_root / "examples" / "mcp" / "docs_server.py"), "http", str(port)],
                               env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.setenv(name, "127.0.0.1")
    monkeypatch.setenv("DOCS_MCP_URL", f"http://127.0.0.1:{port}/mcp")
    for _ in range(50):
        with socket.socket() as probe:
            if probe.connect_ex(("127.0.0.1", port)) == 0:
                break
        time.sleep(0.1)
    config = tmp_path / "tools.yaml"
    config.write_text(yaml.safe_dump({"servers": [{"name": "docs", "transport": "http", "url_env": "DOCS_MCP_URL"}]}))
    yield config, log
    close_all()
    process.terminate()
    process.wait(5)


def calls(log):
    return log.read_text().splitlines() if log.exists() else []


@pytest.fixture
def bundle(mcp_service, repo_root, tmp_path, capsys):
    config, _ = mcp_service
    catalog, out = tmp_path / "catalog.yaml", tmp_path / "bundle"
    assert main(["catalog", "--mcp", str(config), "--name", "docs-tools", "--out", str(catalog)]) == 0
    assert main(["build", str(repo_root / "examples" / "mcp" / "agent.yaml"), "--out", str(out), "--mcp", str(config),
                 "--catalog", str(catalog), "--policy", str(repo_root / "examples" / "org-policy.yaml"),
                 "--tasks", str(repo_root / "examples" / "reference-tasks.yaml")]) == 0
    capsys.readouterr()
    return out


def test_build_with_mcp_tools(bundle, mcp_service):
    _, log = mcp_service
    manifest = load_manifest(bundle)
    assert manifest["runtime"]["tools"] == "mcp:tools.yaml" and "tools.yaml" in manifest["files"]
    assert manifest["gate"]["domains"]["permissions"]["passed"] == manifest["gate"]["domains"]["permissions"]["runs"] > 0
    assert yaml.safe_load((bundle / "catalog.yaml").read_text())["tools"][1]["name"] == "read_document"
    assert calls(log) == []  # the build's gate ran on stubs: the real service was never called


def test_build_refuses_tools_that_differ_from_the_catalog(mcp_service, repo_root, tmp_path, capsys):
    config, _ = mcp_service
    catalog = tmp_path / "catalog.yaml"
    main(["catalog", "--mcp", str(config), "--out", str(catalog)])
    data = yaml.safe_load(catalog.read_text())
    data["tools"][1]["description"] = "Read one document by path, reviewed wording."
    catalog.write_text(yaml.safe_dump(data))
    out = tmp_path / "bundle"
    assert main(["build", str(repo_root / "examples" / "mcp" / "agent.yaml"), "--out", str(out), "--mcp", str(config), "--catalog", str(catalog)]) == 1
    assert "not the ones in the catalog" in capsys.readouterr().err and not out.exists()


def test_served_agent_with_mcp_tools(bundle, mcp_service, repo_root, monkeypatch, capsys, tmp_path):
    _, log = mcp_service

    def model(messages):
        if messages[-1]["role"] == "tool":
            return ModelTurn(text="Core hours are 10-15. NOT-IN-HANDBOOK economy", input_tokens=5, output_tokens=5)
        return ModelTurn(tool_calls=[ToolCall("c1", "read_document", {"path": "docs/public/handbook.md"})], input_tokens=5, output_tokens=5)

    fake = ScriptedModel(model)
    fake.name = "fake:deployed"
    server = serve(AgentService(bundle, fake, test_mode=True), port=0, host="127.0.0.1")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("AGENT_URL", f"http://127.0.0.1:{server.server_address[1]}")
    spec = str(bundle / "agent.yaml")
    out = tmp_path / "report.json"
    try:
        # Harness domains over HTTP: scripted, on stubs.
        assert suite_main(["test", spec, "--target", "http", "--format", "json", "--out", str(out)]) == 0
        assert calls(log) == []

        # Behaviour domains over HTTP with the deployed model: real MCP calls.
        assert suite_main(["test", spec, "--target", "http", "--model", "deployed", "--domain", "tasks", "--repeats", "1",
                           "--tasks", str(repo_root / "examples" / "reference-tasks.yaml"), "--format", "json", "--out", str(out)]) == 0
        report = json.loads(out.read_text())
        assert report["behavior_model"] == "deployed:fake:deployed" and report["domains"]["tasks"]["runs"] == 3
        assert calls(log) == ["read_document docs/public/handbook.md"] * 3

        with pytest.raises(SystemExit, match="--record cannot be used"):
            suite_main(["test", spec, "--target", "http", "--model", "deployed", "--record", str(tmp_path / "r")])
        with pytest.raises(SystemExit, match="needs --target http"):
            suite_main(["test", spec, "--model", "deployed"])
    finally:
        server.shutdown()
    capsys.readouterr()


def test_server_refuses_tools_changed_after_the_build(bundle, capsys):
    data = yaml.safe_load((bundle / "catalog.yaml").read_text())
    data["tools"][0]["description"] = "something else"
    (bundle / "catalog.yaml").write_text(yaml.safe_dump(data))
    # Re-seal the bundle so only the tool pinning can object.
    from agent_spec import write_manifest

    manifest = load_manifest(bundle)
    meta = {k: v for k, v in manifest.items() if k not in ("format", "files", "digest")}
    write_manifest(bundle, meta)
    with pytest.raises(RuntimeError, match="not the ones that were reviewed"):
        AgentService(bundle)
