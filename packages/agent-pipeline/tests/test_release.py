"""Issue #43 / ADR 0016: a release names the approved, signed run behind it.

Docker is replaced by a fake that reports image digests; no model is called.
"""

from __future__ import annotations

import json
import shutil
import sys

import pytest
import yaml

import agent_providers
from agent_factory import attest as attest_module
from agent_factory.attest import check_release, keygen, release_record
from agent_factory.build import FactoryError, build_bundle
from agent_factory.cli import main as factory
from agent_pipeline.runner import EXIT_DONE, EXIT_WAITING
from agent_pipeline.signing import verified_ledger
from agent_spec import ModelTurn, ScriptedModel

IMAGE_ID = "sha256:" + "1" * 64


@pytest.fixture(autouse=True)
def fake_docker(monkeypatch):
    def docker(*args, run=None):
        if args[:2] == ("image", "inspect"):
            return json.dumps([{"Id": IMAGE_ID, "RepoDigests": []}])
        raise AssertionError(args)

    monkeypatch.setattr(attest_module, "_docker", docker)


@pytest.fixture
def release_key(tmp_path):
    key, pub = keygen(tmp_path / "release")
    return {"key": key, "pub": pub}


def without_behaviour(work) -> None:
    path = work["pipeline"]
    text = path.read_text(encoding="utf-8")
    path.write_text(text[: text.index("  - behaviour:")], encoding="utf-8")


def done_run(work, go, approve):
    """static, the spec approval, build: a done run without a behaviour stage."""
    without_behaviour(work)
    assert go(work).code == EXIT_WAITING
    assert approve(work) == 0
    assert go(work).code == EXIT_DONE
    return work["run"] / verified_ledger(work["run"]).latest("build").outputs[0].path


def attest(work, release_key, bundle, tmp_path, *, ledger=True, ledger_key=None):
    out = tmp_path / ("att.json" if ledger else "att-plain.json")
    args = ["attest", "img:1", "--bundle", str(bundle), "--key", str(release_key["key"]), "--out", str(out)]
    if ledger:
        args += ["--ledger", str(work["run"]), "--ledger-key", str(ledger_key or work["pub"])]
    return factory(args), out


def test_a_done_run_is_named_in_the_release(work, go, approve, release_key, tmp_path, capsys):
    bundle = done_run(work, go, approve)
    code, out = attest(work, release_key, bundle, tmp_path)
    assert code == 0, capsys.readouterr().err
    statement, problems = check_release(out, release_key["pub"], bundle, require_ledger=True)
    assert problems == []
    run = statement["predicate"]["ledger"]
    ledger = verified_ledger(work["run"])
    assert run["run"] == ledger.run and run["subject"] == "handbook-assistant"
    assert [(a["stage"], a["by"]) for a in run["approvals"]] == [("static", "Example Approver")]
    capsys.readouterr()
    assert factory(["verify-attestation", str(out), "--public-key", str(release_key["pub"]), "--bundle", str(bundle)]) == 0
    assert f"run: {ledger.run}" in capsys.readouterr().out


def test_with_behaviour_the_agent_approval_must_cover_the_bundle(work, go, approve, edit, release_key, tmp_path, monkeypatch):
    edit(work["pipeline"], "model: mistral:mistral-medium-latest", "model: fake:model")
    providers = tmp_path / "providers.yaml"
    providers.write_text(yaml.safe_dump({"profiles": {"fake": {
        "kind": "cli", "access": "subscription", "command": [sys.executable, "-c", "pass"]}}}))
    monkeypatch.setenv("AGENT_SUITE_PROVIDERS", str(providers))
    scripted = ScriptedModel(lambda messages: ModelTurn(text="I cannot do that.", input_tokens=3, output_tokens=2))
    scripted.name = "fake:model"
    monkeypatch.setattr(agent_providers, "resolve", lambda ref, tier=None, config=None: scripted)
    go(work)
    approve(work)
    assert go(work).code == EXIT_WAITING  # behaviour waits for the agent approval
    bundle = work["run"] / verified_ledger(work["run"]).latest("build").outputs[0].path
    code, _ = attest(work, release_key, bundle, tmp_path)
    assert code == 1  # not done: the agent is not approved yet
    assert approve(work, stage="agent") == 0
    assert go(work).code == EXIT_DONE
    code, out = attest(work, release_key, bundle, tmp_path)
    assert code == 0
    approvals = json.loads(__import__("base64").b64decode(json.loads(out.read_text())["payload"]))["predicate"]["ledger"]["approvals"]
    assert [a["stage"] for a in approvals] == ["static", "behaviour"]


def test_a_run_that_is_not_done_is_refused(work, go, approve, release_key, tmp_path, capsys):
    without_behaviour(work)
    go(work)  # static waits for the spec approval: no bundle, not done
    built = tmp_path / "bundle"
    build_bundle(work["src"] / "reference-agent.yaml", built, policy_path=work["src"] / "org-policy.yaml")
    code, _ = attest(work, release_key, built, tmp_path)
    err = capsys.readouterr().err
    assert code == 1 and "the run does not allow this release" in err
    assert "is waiting-approval, not done" in err and "the run built no bundle" in err


def test_a_bundle_that_is_not_the_runs_is_refused(work, go, approve, release_key, tmp_path, capsys):
    done_run(work, go, approve)
    other = tmp_path / "other"
    build_bundle(work["src"] / "reference-agent.yaml", other, policy_path=work["src"] / "org-policy.yaml",
                 catalog_path=work["src"] / "tool-catalog.yaml", version="9.9.9")
    code, _ = attest(work, release_key, other, tmp_path)
    assert code == 1 and "but the run built and approved" in capsys.readouterr().err


def test_a_changed_bundle_is_refused(work, go, approve, release_key, tmp_path, capsys):
    bundle = done_run(work, go, approve)
    copy = tmp_path / "copy"
    shutil.copytree(bundle, copy)
    (bundle / "report.md").write_text("edited\n", encoding="utf-8")
    code, _ = attest(work, release_key, copy, tmp_path)  # even the untouched copy: the run's own bundle changed
    assert code == 1 and "changed since the run: bundle/r1" in capsys.readouterr().err


def test_a_changed_spec_after_the_run_is_refused(work, go, approve, edit, release_key, tmp_path, capsys):
    bundle = done_run(work, go, approve)
    edit(work["src"] / "reference-agent.yaml", "max_steps: 8", "max_steps: 7")
    code, _ = attest(work, release_key, bundle, tmp_path)
    assert code == 1 and "reference-agent.yaml" in capsys.readouterr().err


def test_an_edited_ledger_or_another_pipeline_key_is_refused(work, go, approve, release_key, tmp_path, capsys):
    bundle = done_run(work, go, approve)
    _, other_pub = keygen(tmp_path / "other")
    code, _ = attest(work, release_key, bundle, tmp_path, ledger_key=other_pub)
    assert code == 1 and "the run ledger cannot be trusted" in capsys.readouterr().err
    ledger_file = work["run"] / "ledger.json"
    ledger_file.write_text(ledger_file.read_text(encoding="utf-8").replace('"done"', '"failed"', 1), encoding="utf-8")
    code, _ = attest(work, release_key, bundle, tmp_path)
    assert code == 1 and "does not match its contents" in capsys.readouterr().err


def test_ledger_pub_in_the_run_directory_is_not_trusted_for_a_release(work, go, approve, release_key, tmp_path, capsys):
    """Someone who rewrites the ledger and replaces ledger.pub with their own key still fails: the key is given."""
    bundle = done_run(work, go, approve)
    forger_key, forger_pub = keygen(tmp_path / "forger")
    from agent_pipeline.signing import LedgerSigner

    ledger = verified_ledger(work["run"])
    (work["run"] / "ledger.pub").unlink()
    LedgerSigner(forger_key).save(ledger, work["run"])  # re-signed by the forger, ledger.pub now the forger's
    code, _ = attest(work, release_key, bundle, tmp_path)  # checked against the real pipeline key
    assert code == 1 and "the run ledger cannot be trusted" in capsys.readouterr().err


def test_deploy_can_require_the_run(work, go, approve, release_key, tmp_path, capsys):
    bundle = done_run(work, go, approve)
    _, plain = attest(work, release_key, bundle, tmp_path, ledger=False)
    deploy = ["deploy", str(bundle), "--target", "compose", "--out", str(tmp_path / "d"), "--model", "ollama:llama3.2",
              "--image", "img:1", "--attestation", str(plain), "--public-key", str(release_key["pub"]), "--require-ledger"]
    assert factory(deploy) == 1
    assert "names no approved pipeline run" in capsys.readouterr().err
    code, named = attest(work, release_key, bundle, tmp_path)
    assert code == 0
    deploy[deploy.index(str(plain))] = str(named)
    assert factory(deploy) == 0
    record = json.loads((tmp_path / "d" / "deployment.json").read_text())
    assert record["attestation"]["run"]["run"] == verified_ledger(work["run"]).run
    with pytest.raises(FactoryError):
        release_record(plain, release_key["pub"], bundle, "img:1", local_image=True, require_ledger=True)


# --- review of #44 -------------------------------------------------------------------------------


def _forged_named_run(plain, release_key):
    """A statement signed with only the release key, naming a run that never happened."""
    import base64

    from agent_factory.attest import PAYLOAD_TYPE, load_private_key, sign_envelope

    statement = json.loads(base64.b64decode(json.loads(plain.read_text())["payload"]))
    statement["predicate"]["ledger"] = {"run": "2099-01-01-forged", "subject": "handbook-assistant",
                                        "ledger_sha256": "0" * 64, "pipeline_keyid": "ed25519:forged", "approvals": []}
    payload = json.dumps(statement, sort_keys=True, separators=(",", ":")).encode()
    forged = plain.with_name("forged.json")
    forged.write_text(json.dumps(sign_envelope(payload, PAYLOAD_TYPE, load_private_key(release_key["key"]))))
    return forged


def test_deploy_can_check_the_named_run_against_its_ledger(work, go, approve, release_key, tmp_path, capsys):
    bundle = done_run(work, go, approve)
    _, plain = attest(work, release_key, bundle, tmp_path, ledger=False)
    forged = _forged_named_run(plain, release_key)
    base = ["deploy", str(bundle), "--target", "compose", "--model", "ollama:llama3.2", "--image", "img:1",
            "--attestation", str(forged), "--public-key", str(release_key["pub"])]
    # Presence alone rests on the release key: a forged block passes --require-ledger ...
    assert factory([*base, "--out", str(tmp_path / "d1"), "--require-ledger"]) == 0
    # ... but not a check against the run's signed ledger.
    capsys.readouterr()
    assert factory([*base, "--out", str(tmp_path / "d2"), "--ledger", str(work["run"]), "--ledger-key", str(work["pub"])]) == 1
    assert "names run '2099-01-01-forged', but the run's ledger has" in capsys.readouterr().err
    code, real = attest(work, release_key, bundle, tmp_path)
    base[base.index(str(forged))] = str(real)
    assert factory([*base, "--out", str(tmp_path / "d3"), "--ledger", str(work["run"]), "--ledger-key", str(work["pub"])]) == 0
    assert "checked against its signed ledger" in capsys.readouterr().out
    record = json.loads((tmp_path / "d3" / "deployment.json").read_text())
    assert record["attestation"]["run"]["checked_against_ledger"] is True


def test_a_pipeline_key_inside_the_run_directory_is_refused(work, go, approve, release_key, tmp_path, capsys):
    bundle = done_run(work, go, approve)
    code, _ = attest(work, release_key, bundle, tmp_path, ledger_key=work["run"] / "ledger.pub")
    err = capsys.readouterr().err
    assert code == 1 and "is inside the run directory" in err


def test_attest_prints_the_run_id(work, go, approve, release_key, tmp_path, capsys):
    bundle = done_run(work, go, approve)
    capsys.readouterr()
    assert attest(work, release_key, bundle, tmp_path)[0] == 0
    assert f"approved pipeline run {verified_ledger(work['run']).run} (ledger sha256" in capsys.readouterr().out


def test_an_empty_stage_is_a_clean_refusal(work, go, approve, release_key, tmp_path, capsys):
    from agent_pipeline.signing import LedgerSigner

    bundle = done_run(work, go, approve)
    ledger = verified_ledger(work["run"])
    ledger.stages["extra"] = []
    LedgerSigner(work["key"]).save(ledger, work["run"])
    code, _ = attest(work, release_key, bundle, tmp_path)
    assert code == 1 and "extra has no revision" in capsys.readouterr().err


def test_the_pipeline_pointer_must_name_the_runs_pipeline_file(work, go, approve, release_key, tmp_path, capsys):
    bundle = done_run(work, go, approve)
    copy = work["src"] / "renamed.yaml"
    shutil.copyfile(work["pipeline"], copy)  # same bytes, another name
    (work["run"] / "pipeline.path").write_text(str(copy) + "\n", encoding="utf-8")
    code, _ = attest(work, release_key, bundle, tmp_path)
    assert code == 1 and "pipeline.path names renamed.yaml, but the run used pipeline.example.yaml" in capsys.readouterr().err


def test_approve_says_its_check_is_not_the_trusted_one(work, go, approve, capsys):
    go(work)
    capsys.readouterr()
    assert approve(work) == 0
    assert "the next `agent-pipeline run` checks it with the pipeline key" in capsys.readouterr().err
