import json
import re

import pytest

from agent_factory.cli import main
from agent_factory.targets.cloudrun import hcl, service_account_id

DIGEST = "europe-north1-docker.pkg.dev/demo-project/agents/handbook-assistant@sha256:" + "a" * 64


@pytest.fixture
def bundle(tmp_path, repo_root, capsys):
    out = tmp_path / "bundle"
    assert main(["build", str(repo_root / "examples" / "reference-agent.yaml"), "--out", str(out)]) == 0
    capsys.readouterr()
    return out


def deploy(bundle, tmp_path, *extra):
    out = tmp_path / "cr"
    args = ["deploy", str(bundle), "--target", "cloudrun", "--out", str(out), "--model", "mistral:mistral-small-latest",
            "--project", "demo-project", "--region", "europe-north1", "--image", DIGEST, *extra]
    return main(args), out


def test_renders_a_terraform_root_with_the_module(bundle, tmp_path, capsys):
    code, out = deploy(bundle, tmp_path, "--pass-env", "MISTRAL_API_KEY", "--secret", "MISTRAL_API_KEY=mistral-key",
                       "--pass-env", "DOCS_MCP_URL", "--invoker", "group:ai@example.com")
    assert code == 0, capsys.readouterr().err
    main_tf = re.sub(r" +=", " =", (out / "main.tf").read_text())  # the column alignment is terraform fmt's
    assert 'source = "./modules/cloud-run-service"' in main_tf
    assert 'secret_env = { "MISTRAL_API_KEY" = "mistral-key", "DOCS_MCP_URL" = "docs-mcp-url" }' in main_tf
    assert 'env = { "AGENT_MODEL" = "mistral:mistral-small-latest" }' in main_tf
    assert 'ingress = "INGRESS_TRAFFIC_INTERNAL_LOAD_BALANCER"' in main_tf
    assert 'invokers = ["group:ai@example.com"]' in main_tf
    assert 'service_account_id = "svc-handbook-assistant"' in main_tf
    assert 'labels = { "agent" = "handbook-assistant", "managed-by" = "agent-factory" }' in main_tf
    assert '"agentsuite.io/bundle-digest" = "sha256:' in main_tf
    assert "AGENT_TEST_MODE" not in main_tf and "AGENT_TOKEN" not in main_tf
    assert sorted(p.name for p in (out / "modules" / "cloud-run-service").iterdir()) == ["main.tf", "outputs.tf", "variables.tf", "versions.tf"]
    record = json.loads((out / "deployment.json").read_text())
    assert record["platform"]["project"] == "demo-project" and record["card"]["owner"] == "platform-team"
    assert "terraform init && terraform apply" in capsys.readouterr().out


def test_wide_access_is_warned(bundle, tmp_path, capsys):
    code, _ = deploy(bundle, tmp_path, "--invoker", "domain:example.com", "--ingress", "all")
    assert code == 0
    printed = capsys.readouterr().out
    assert "domain:example.com lets every account" in printed and "--ingress all accepts traffic" in printed


@pytest.mark.parametrize("extra, message", [
    (["--image", "registry/x:1.0"], "not pinned by digest"),
    (["--project", "Bad_Project"], "--project must be"),
    (["--region", "nowhere"], "--region must be"),
    (["--invoker", "allUsers"], "public access is refused"),
    (["--ingress", "public"], "--ingress must be one of"),
    (["--no-token"], "always require callers to authenticate"),
    (["--min-instances", "3", "--max-instances", "2"], "min <= max"),
])
def test_invalid_cloud_run_settings(bundle, tmp_path, capsys, extra, message):
    code, out = deploy(bundle, tmp_path, *extra)
    assert code == 1 and message in capsys.readouterr().err and not out.exists()


def test_secret_must_name_a_passed_variable(bundle, tmp_path, capsys):
    code, _ = deploy(bundle, tmp_path, "--secret", "OTHER=x")
    assert code == 1 and "NAME=SECRET_ID for a NAME given with --pass-env" in capsys.readouterr().err


def test_smoke_needs_a_url_for_cloud_run(bundle, tmp_path, capsys):
    _, out = deploy(bundle, tmp_path)
    capsys.readouterr()
    assert main(["smoke", str(out)]) == 1
    assert "give --url for a cloudrun deployment" in capsys.readouterr().err


def test_helpers():
    assert hcl({"A": "b", "C": ["d"]}) == '{ "A" = "b", "C" = ["d"] }' and hcl({}) == "{}" and hcl(True) == "true"
    assert hcl('quote " and ${x}') == '"quote \\" and ${x}"'
    assert service_account_id("svc-handbook-assistant") == "svc-handbook-assistant"
    assert service_account_id("Svc_A") == "svc-a-agent"
    assert len(service_account_id("x" * 50)) == 30
    assert service_account_id("123-abc-def") == "abc-def"
