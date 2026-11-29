"""SBOM and signed attestations. Docker is replaced by a fake; CI runs the real thing."""

import base64
import json
import os
import stat

import pytest

from agent_factory import attest, use_docker
from agent_factory.cli import main

IMAGE_ID = "sha256:" + "1" * 64
REPO = "registry.example/agents/handbook-assistant@sha256:" + "2" * 64


@pytest.fixture
def fake_docker(monkeypatch):
    def docker(*args, run=None):
        if args[:2] == ("image", "inspect"):
            return json.dumps([{"Id": IMAGE_ID, "RepoDigests": [REPO]}])
        if args[0] == "run":
            return json.dumps({"python": [["pydantic", "2.0.0"], ["agentsuite-spec", "0.1.0"]],
                               "deb": [["libc6", "2.36-9", "amd64"]]})
        raise AssertionError(args)

    previous = use_docker(docker)
    yield
    use_docker(previous)


@pytest.fixture
def release(tmp_path, repo_root, capsys, fake_docker):
    bundle, keys = tmp_path / "bundle", tmp_path / "keys"
    assert main(["build", str(repo_root / "examples" / "reference-agent.yaml"), "--out", str(bundle),
                 "--policy", str(repo_root / "examples" / "org-policy.yaml")]) == 0
    assert main(["keygen", "--out", str(keys)]) == 0
    assert main(["sbom", "img:1", "--out", str(tmp_path / "sbom.json")]) == 0
    assert main(["attest", "img:1", "--bundle", str(bundle), "--key", str(keys / "signing.key"),
                 "--sbom", str(tmp_path / "sbom.json"), "--out", str(tmp_path / "att.json")]) == 0
    capsys.readouterr()
    return {"bundle": bundle, "keys": keys, "att": tmp_path / "att.json", "sbom": tmp_path / "sbom.json"}


def test_keygen_protects_the_private_key(release, capsys):
    assert stat.S_IMODE(os.stat(release["keys"] / "signing.key").st_mode) == 0o600
    assert main(["keygen", "--out", str(release["keys"])]) == 1
    assert "refusing to overwrite" in capsys.readouterr().err


def test_sbom_is_cyclonedx(release):
    bom = json.loads(release["sbom"].read_text())
    assert bom["bomFormat"] == "CycloneDX" and bom["specVersion"] == "1.5"
    assert [c["purl"] for c in bom["components"]] == [
        "pkg:deb/debian/libc6@2.36-9?arch=amd64", "pkg:pypi/agentsuite-spec@0.1.0", "pkg:pypi/pydantic@2.0.0"]
    assert bom["metadata"]["component"]["version"] == IMAGE_ID


def test_attestation_is_a_signed_in_toto_statement(release):
    envelope = json.loads(release["att"].read_text())
    statement = attest.verify(envelope, release["keys"] / "signing.pub")
    assert statement["_type"] == "https://in-toto.io/Statement/v1"
    assert attest.subject_digests(statement) == {IMAGE_ID, "sha256:" + "2" * 64}
    predicate = statement["predicate"]
    manifest = json.loads((release["bundle"] / "bundle.json").read_text())
    assert predicate["bundle"]["digest"] == manifest["digest"] and predicate["policy"] == "example-org-ai-policy@1.0"
    assert len(predicate["sbom"]["sha256"]) == 64 and predicate["gate"]["passed"] is True


def test_verification_catches_tampering_and_wrong_keys(release, tmp_path, capsys):
    pub = str(release["keys"] / "signing.pub")
    assert main(["verify-attestation", str(release["att"]), "--public-key", pub, "--bundle", str(release["bundle"]),
                 "--image", REPO.replace("registry.example/agents/handbook-assistant", "anything")]) == 0
    assert "signature valid" in capsys.readouterr().out

    envelope = json.loads(release["att"].read_text())
    statement = json.loads(base64.b64decode(envelope["payload"]))
    statement["predicate"]["gate"]["manual_controls"] = []
    forged = dict(envelope, payload=base64.b64encode(json.dumps(statement).encode()).decode())
    (tmp_path / "forged.json").write_text(json.dumps(forged))
    assert main(["verify-attestation", str(tmp_path / "forged.json"), "--public-key", pub]) == 1
    assert "signature is not valid" in capsys.readouterr().err

    main(["keygen", "--out", str(tmp_path / "other")])
    assert main(["verify-attestation", str(release["att"]), "--public-key", str(tmp_path / "other" / "signing.pub")]) == 1
    assert "not signed by key" in capsys.readouterr().err


def test_verification_checks_bundle_and_image(release, capsys):
    pub = str(release["keys"] / "signing.pub")
    assert main(["verify-attestation", str(release["att"]), "--public-key", pub, "--image", "x@sha256:" + "9" * 64]) == 1
    assert "is not a subject" in capsys.readouterr().out
    assert main(["verify-attestation", str(release["att"]), "--public-key", pub, "--image", "img:1"]) == 1
    assert "not pinned by digest" in capsys.readouterr().out
    assert main(["verify-attestation", str(release["att"]), "--public-key", pub, "--image", "img:1", "--local"]) == 0
    (release["bundle"] / "agent.yaml").write_text((release["bundle"] / "agent.yaml").read_text() + "\n")
    assert main(["verify-attestation", str(release["att"]), "--public-key", pub, "--bundle", str(release["bundle"])]) == 1
    assert "file changed after the build" in capsys.readouterr().out


def test_deploy_requires_a_matching_attestation(release, tmp_path, capsys, repo_root):
    pub, att = str(release["keys"] / "signing.pub"), str(release["att"])
    out = tmp_path / "deploy"
    assert main(["deploy", str(release["bundle"]), "--target", "compose", "--out", str(out), "--model", "fake:m",
                 "--image", "img:1", "--attestation", att, "--public-key", pub]) == 0
    record = json.loads((out / "deployment.json").read_text())
    assert record["attestation"]["keyid"].startswith("ed25519:") and IMAGE_ID in record["attestation"]["subjects"]
    capsys.readouterr()

    other = tmp_path / "other-bundle"
    main(["build", str(repo_root / "examples" / "reference-agent.yaml"), "--out", str(other)])
    assert main(["deploy", str(other), "--target", "compose", "--out", str(tmp_path / "d2"), "--model", "fake:m",
                 "--image", "img:1", "--attestation", att, "--public-key", pub]) == 1
    assert "is for bundle" in capsys.readouterr().err and not (tmp_path / "d2").exists()
    assert main(["deploy", str(release["bundle"]), "--target", "compose", "--out", str(tmp_path / "d3"), "--model", "fake:m",
                 "--attestation", att]) == 1
    assert "go together" in capsys.readouterr().err
