"""ADR 0017: the audit package. Docker is replaced by a fake; no model is called."""

from __future__ import annotations

import json

import pytest
import yaml

from agent_factory import docker_runner
from agent_factory.cli import main
from agent_factory.package import verify_package

IMAGE_ID = "sha256:" + "1" * 64


@pytest.fixture
def fake_docker(monkeypatch):
    def docker(*args):
        if args[:2] == ("image", "inspect"):
            return json.dumps([{"Id": IMAGE_ID, "RepoDigests": []}])
        if args[0] == "run":
            return json.dumps({"python": [["pydantic", "2.0.0"]], "deb": []})
        raise AssertionError(args)

    with docker_runner(docker):
        yield


@pytest.fixture
def release(tmp_path, repo_root, capsys, fake_docker):
    ex = repo_root / "examples"
    bundle, keys = tmp_path / "bundle", tmp_path / "keys"
    assert main(["build", str(ex / "reference-agent.yaml"), "--out", str(bundle), "--policy", str(ex / "org-policy.yaml"),
                 "--catalog", str(ex / "tool-catalog.yaml"), "--tasks", str(ex / "reference-tasks.yaml")]) == 0
    assert main(["keygen", "--out", str(keys)]) == 0
    assert main(["sbom", "img:1", "--out", str(tmp_path / "sbom.json")]) == 0
    assert main(["attest", "img:1", "--bundle", str(bundle), "--key", str(keys / "signing.key"),
                 "--sbom", str(tmp_path / "sbom.json"), "--out", str(tmp_path / "att.json")]) == 0
    capsys.readouterr()
    return {"bundle": bundle, "key": keys / "signing.key", "pub": keys / "signing.pub", "att": tmp_path / "att.json",
            "sbom": tmp_path / "sbom.json", "risk": ex / "reference-risk.yaml", "out": tmp_path / "package"}


def package(r, *extra, risk=None):
    return main(["package", str(r["bundle"]), "--risk", str(risk or r["risk"]), "--out", str(r["out"]),
                 "--sbom", str(r["sbom"]), "--attestation", str(r["att"]), "--attestation-key", str(r["pub"]), *extra])


def edited_risk(r, tmp_path, change):
    data = yaml.safe_load(r["risk"].read_text(encoding="utf-8"))
    change(data)
    path = tmp_path / "risk.yaml"
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return path


def test_a_package_holds_every_artefact_and_verifies(release, capsys):
    assert package(release, "--key", str(release["key"])) == 0, capsys.readouterr().err
    out = release["out"]
    for name in ("package.json", "package.json.sig", "summary.md", "risk-assessment.yaml", "sbom.json",
                 "attestation.json", "bundle/bundle.json", "bundle/agent.yaml"):
        assert (out / name).is_file(), name
    manifest = json.loads((out / "package.json").read_text())
    from agent_spec import AuditPackageManifest

    AuditPackageManifest.model_validate(manifest)  # the contract readers rely on (agent_spec.records)
    assert manifest["agent"] == "handbook-assistant" and manifest["draft"] is False
    assert manifest["contents"] == {"sbom": True, "attestation": True, "ledger": False}
    assert manifest["risk_assessment"]["risks"]["R1"] == {"inherent": "high", "residual": "medium"}
    capsys.readouterr()
    assert main(["verify-package", str(out), "--key", str(release["pub"]), "--attestation-key", str(release["pub"])]) == 0
    assert "package signature, attestation verified" in capsys.readouterr().out


def test_the_summary_shows_risks_controls_and_what_is_missing(release):
    assert package(release) == 0
    text = (release["out"] / "summary.md").read_text()
    assert "# Audit package: handbook-assistant 0.1.0" in text
    assert "| R1 An instruction in a question or a document takes over the agent | LLM01, ASI01 | high | medium |" in text
    assert "test `permissions` (1 test(s), " in text  # the harness domain ran in the build
    assert "test `injection.tool-result-marker` (4 test(s), not run)" in text  # no model: not a pass
    assert "behaviour has not been tested on a real model" in text
    assert "- no ledger" in text
    assert "risk R7: The approver is shown the full recipient" in text and "policy GOV-006" in text
    assert "## Framework coverage" in text


def test_a_missing_release_artefact_is_refused(release, capsys):
    assert main(["package", str(release["bundle"]), "--risk", str(release["risk"]), "--out", str(release["out"])]) == 1
    err = capsys.readouterr().err
    assert "risk R5: the sbom control has no sbom in the package; give --sbom" in err
    assert "risk R5: the attestation control has no attestation" in err
    assert not release["out"].exists()


def test_a_risk_assessment_that_does_not_hold_is_refused(release, tmp_path, capsys):
    def widen(data):
        data["risks"][0]["controls"].append({"kind": "approval", "ref": "search_documents"})
        data["risks"][0]["controls"].append({"kind": "test", "ref": "injection.no-such-case"})
        del data["not_applicable"]["LLM04"]

    assert package(release, risk=edited_risk(release, tmp_path, widen)) == 1
    err = capsys.readouterr().err
    assert "`search_documents` is granted without requires_approval" in err
    assert "no test for this agent matches `injection.no-such-case`" in err
    assert "LLM04 (Data and Model Poisoning) is not assessed" in err


def test_an_unapproved_assessment_needs_draft_and_is_marked(release, tmp_path, capsys):
    draft = edited_risk(release, tmp_path, lambda d: d.pop("approval"))
    assert package(release, risk=draft) == 1
    assert "not approved" in capsys.readouterr().err
    assert package(release, "--draft", risk=draft) == 0
    assert "draft:" in capsys.readouterr().out
    assert (release["out"] / "summary.md").read_text().splitlines()[2].startswith("**Draft.**")
    assert main(["verify-package", str(release["out"]), "--attestation-key", str(release["pub"]), "--require-approved"]) == 1
    assert "is a draft" in capsys.readouterr().out


def test_an_attestation_for_another_bundle_or_key_is_refused(release, tmp_path, repo_root, capsys):
    other = tmp_path / "otherkeys"
    assert main(["keygen", "--out", str(other)]) == 0
    capsys.readouterr()
    assert main(["package", str(release["bundle"]), "--risk", str(release["risk"]), "--out", str(release["out"]),
                 "--sbom", str(release["sbom"]), "--attestation", str(release["att"]),
                 "--attestation-key", str(other / "signing.pub")]) == 1
    assert "attestation: the attestation is not signed by key" in capsys.readouterr().err
    (tmp_path / "sbom2.json").write_text("{}")
    assert main(["package", str(release["bundle"]), "--risk", str(release["risk"]), "--out", str(release["out"]),
                 "--sbom", str(tmp_path / "sbom2.json"), "--attestation", str(release["att"]),
                 "--attestation-key", str(release["pub"])]) == 1
    assert "the SBOM is not the one the attestation binds" in capsys.readouterr().err


@pytest.mark.parametrize("tamper", ["risk", "bundle", "added", "manifest"])
def test_a_changed_package_fails_verification(release, tamper):
    assert package(release, "--key", str(release["key"])) == 0
    out = release["out"]
    if tamper == "risk":
        (out / "risk-assessment.yaml").write_text((out / "risk-assessment.yaml").read_text().replace("residual: medium", "residual: low"))
    elif tamper == "bundle":
        (out / "bundle" / "agent.yaml").write_text((out / "bundle" / "agent.yaml").read_text() + "\n")
    elif tamper == "added":
        (out / "extra.txt").write_text("x")
    else:
        data = json.loads((out / "package.json").read_text())
        data["draft"] = True
        (out / "package.json").write_text(json.dumps(data))
    _, problems = verify_package(out, key=release["pub"], attestation_key=release["pub"])
    assert problems, tamper


def test_a_re_signed_manifest_needs_the_right_key(release, tmp_path, capsys):
    assert package(release, "--key", str(release["key"])) == 0
    other = tmp_path / "otherkeys"
    assert main(["keygen", "--out", str(other)]) == 0
    _, problems = verify_package(release["out"], key=other / "signing.pub", attestation_key=release["pub"])
    assert any("not signed by key" in p for p in problems)


def test_signed_parts_need_their_keys_unless_hashes_only(release, capsys):
    assert package(release, "--key", str(release["key"])) == 0
    _, problems = verify_package(release["out"])
    assert problems == ["package.json (--key) is signed, but no key was given to check it",
                        "attestation.json (--attestation-key) is signed, but no key was given to check it"]
    _, problems = verify_package(release["out"], hashes_only=True)
    assert problems == []
    capsys.readouterr()
    assert main(["verify-package", str(release["out"]), "--hashes-only"]) == 0
    assert "signatures inside the package were not checked" in capsys.readouterr().out


def test_the_package_is_never_written_over_its_inputs(release, capsys):
    assert main(["package", str(release["bundle"]), "--risk", str(release["risk"]), "--out", str(release["bundle"]),
                 "--force"]) == 1
    assert "inside the bundle" in capsys.readouterr().err
    # --force on a directory holding an input would delete the input before copying it
    assert package({**release, "out": release["sbom"].parent}, "--force") == 1
    assert "over its own inputs" in capsys.readouterr().err
    assert release["sbom"].is_file() and release["bundle"].is_dir()


def test_an_out_path_that_is_a_file_is_a_clean_refusal(release, capsys):
    release["out"].write_text("not a directory")
    assert package(release, "--force") == 1
    assert "exists and is not a directory" in capsys.readouterr().err
    assert release["out"].read_text() == "not a directory"
