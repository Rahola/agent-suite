"""ADR 0017: an audit package with the run that approved the bundle. Docker is faked; no model is called."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from agent_factory import attest as attest_module
from agent_factory.attest import keygen
from agent_factory.cli import main as factory
from agent_factory.package import verify_package
from agent_pipeline.runner import EXIT_DONE, EXIT_WAITING
from agent_pipeline.signing import verified_ledger

IMAGE_ID = "sha256:" + "1" * 64
EXAMPLES_RISK = Path(__file__).resolve().parents[3] / "examples" / "reference-risk.yaml"


def done_run(work, go, approve):
    """static, the spec approval, build: a done run without a behaviour stage (as in test_release)."""
    text = work["pipeline"].read_text(encoding="utf-8")
    work["pipeline"].write_text(text[: text.index("  - behaviour:")], encoding="utf-8")
    assert go(work).code == EXIT_WAITING
    assert approve(work) == 0
    assert go(work).code == EXIT_DONE
    return work["run"] / verified_ledger(work["run"]).latest("build").outputs[0].path


@pytest.fixture(autouse=True)
def fake_docker(monkeypatch):
    def docker(*args, run=None):
        if args[:2] == ("image", "inspect"):
            return json.dumps([{"Id": IMAGE_ID, "RepoDigests": []}])
        if args[0] == "run":
            return json.dumps({"python": [["pydantic", "2.0.0"]], "deb": []})
        raise AssertionError(args)

    monkeypatch.setattr(attest_module, "_docker", docker)


@pytest.fixture
def released(work, go, approve, tmp_path, capsys):
    bundle = done_run(work, go, approve)
    key, pub = keygen(tmp_path / "release")
    assert factory(["sbom", "img:1", "--out", str(tmp_path / "sbom.json")]) == 0
    out = tmp_path / "att.json"
    assert factory(["attest", "img:1", "--bundle", str(bundle), "--key", str(key), "--sbom", str(tmp_path / "sbom.json"),
                    "--ledger", str(work["run"]), "--ledger-key", str(work["pub"]), "--out", str(out)]) == 0
    capsys.readouterr()
    return {"bundle": bundle, "key": key, "pub": pub, "att": out, "sbom": tmp_path / "sbom.json", "out": tmp_path / "package"}


def package(work, r, *extra):
    return factory(["package", str(r["bundle"]), "--risk", str(EXAMPLES_RISK), "--out", str(r["out"]),
                    "--sbom", str(r["sbom"]), "--attestation", str(r["att"]), "--attestation-key", str(r["pub"]),
                    "--ledger", str(work["run"]), "--ledger-key", str(work["pub"]), *extra])


def test_the_package_carries_the_approved_run(work, released, capsys):
    assert package(work, released) == 0, capsys.readouterr().err
    out = released["out"]
    assert (out / "ledger" / "ledger.json").is_file() and (out / "ledger" / "ledger.json.sig").is_file()
    assert not (out / "ledger" / "ledger.pub").exists()  # a key taken from the package would prove nothing
    manifest = json.loads((out / "package.json").read_text())
    assert manifest["contents"]["ledger"] is True
    assert manifest["checks"]["ledger"]["approvals"][0]["by"] == "Example Approver"
    assert "Approvals in the run: static by Example Approver" in (out / "summary.md").read_text()
    _, problems = verify_package(out, attestation_key=released["pub"], ledger_key=work["pub"])
    assert problems == []


def test_a_ledger_without_its_key_or_with_another_key_does_not_verify(work, released, tmp_path):
    assert package(work, released) == 0
    _, problems = verify_package(released["out"], attestation_key=released["pub"])
    assert problems == ["the run ledger (--ledger-key) is signed, but no key was given to check it"]
    _, other = keygen(tmp_path / "other")
    _, problems = verify_package(released["out"], attestation_key=released["pub"], ledger_key=other)
    assert any(p.startswith("ledger: the signature of") for p in problems)


def test_a_run_that_is_not_done_is_refused(work, released, go, edit, approve, capsys):
    edit(work["src"] / "reference-agent.yaml", "max_steps: 8", "max_steps: 7")
    go(work)  # the spec changed: the run waits for the spec approval again
    assert package(work, released) == 1
    assert "ledger: the run does not allow this release" in capsys.readouterr().err
