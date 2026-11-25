"""The pipeline file, kind: Pipeline v0.1 (ADR 0015 decision 2)."""

from __future__ import annotations

import copy
import json
import shutil

import pytest
import yaml

from agent_spec import PipelineError, check_pipeline, load_pipeline, parse_pipeline, pipeline_json_schema

EXAMPLE = "examples/pipeline.example.yaml"
PUBLIC = "-----BEGIN PUBLIC KEY-----\nMCowBQYDK2VwAyEAHOy9M5ZFlRd1ULYA3suoITklevdqrDKNC1uGY+3ka0c=\n-----END PUBLIC KEY-----\n"
# An RSA-sized SubjectPublicKeyInfo header: a public key, but not Ed25519.
NOT_ED25519 = "-----BEGIN PUBLIC KEY-----\nMFwwDQYJKoZIhvcNAQEBBQADSwAwSAJBAL3r\n-----END PUBLIC KEY-----\n"
PRIVATE = "-----BEGIN PRIVATE KEY-----\nMC4CAQAwBQYDK2VwBCIEIA==\n-----END PRIVATE KEY-----\n"


@pytest.fixture
def raw(repo_root):
    return yaml.safe_load((repo_root / EXAMPLE).read_text())


@pytest.fixture
def workdir(tmp_path, repo_root):
    """A copy of the example pipeline and the files it names, to change freely."""
    for name in ("reference-agent.yaml", "org-policy.yaml", "tool-catalog.yaml", "reference-tasks.yaml"):
        shutil.copy(repo_root / "examples" / name, tmp_path / name)
    (tmp_path / "keys").mkdir()
    (tmp_path / "keys" / "example-approver.pub").write_text(PUBLIC)
    shutil.copy(repo_root / EXAMPLE, tmp_path / "pipeline.yaml")
    return tmp_path


def _problems(workdir, raw, access_of=None):
    return check_pipeline(parse_pipeline(raw), workdir, raw=raw, access_of=access_of)


def _reject(raw, change, field):
    data = copy.deepcopy(raw)
    change(data)
    with pytest.raises(PipelineError) as exc:
        parse_pipeline(data)
    assert field in str(exc.value), str(exc.value)
    return str(exc.value)


# --- Schema and examples -----------------------------------------------------------


def test_published_schema_in_sync(repo_root):
    path = "packages/agent-spec/pipeline.schema.json"
    published = json.loads((repo_root / path).read_text())
    assert published == pipeline_json_schema(), f"run: agent-suite schema --kind pipeline > {path}"


def test_example_is_valid_and_complete(repo_root):
    pipeline = load_pipeline(repo_root / EXAMPLE)
    assert pipeline.stage_names() == ["static", "build", "behaviour"]
    raw = yaml.safe_load((repo_root / EXAMPLE).read_text())
    assert check_pipeline(pipeline, repo_root / "examples", raw=raw) == []


def test_adr_example_validates(repo_root):
    text = (repo_root / "docs/adr/0015-pipeline-and-run-ledger.md").read_text()
    block = text.split("### 2. `pipeline.yaml`", 1)[1].split("```yaml", 1)[1].split("```", 1)[0]
    assert parse_pipeline(yaml.safe_load(block)).behaviour().budget.limit_eur == 5.0


# --- Shape: each rejected with a message naming the field ------------------------------


def test_unknown_stage(raw):
    _reject(raw, lambda d: d["stages"].insert(1, "deploy"), "stages")
    _reject(raw, lambda d: d["stages"].insert(1, {"release": {}}), "unknown stage")


def test_behaviour_before_build(raw):
    msg = _reject(raw, lambda d: d["stages"].reverse(), "stages")
    assert "order" in msg


def test_build_without_static_is_a_missing_spec_approval(raw):
    msg = _reject(raw, lambda d: d["stages"].pop(0), "stages")
    assert "approved spec" in msg


def test_behaviour_without_build(raw):
    msg = _reject(raw, lambda d: d["stages"].pop(1), "stages")
    assert "build" in msg


def test_duplicate_stage(raw):
    _reject(raw, lambda d: d["stages"].insert(1, "static"), "more than once")


@pytest.mark.parametrize(
    "change, field",
    [
        (lambda d: d.update(approvals="none"), "approvals"),
        (lambda d: d.update(approvals={"spec": False, "agent": False}), "approvals"),
        (lambda d: d["stages"][2]["behaviour"].update(approval=False), "approval"),
        (lambda d: d["stages"][2]["behaviour"].update(skip_approval=True), "skip_approval"),
    ],
    ids=["approvals off", "approvals map", "approval on behaviour", "skip_approval"],
)
def test_approvals_cannot_be_dropped(raw, change, field):
    """The two approval points are fixed by the format: there is no field that removes them."""
    _reject(raw, change, field)


def test_no_approvers(raw):
    _reject(raw, lambda d: d.update(approvers=[]), "approvers")
    _reject(raw, lambda d: d.pop("approvers"), "approvers")


def test_duplicate_approver_names(raw):
    _reject(raw, lambda d: d["approvers"].append(dict(d["approvers"][0])), "unique")


@pytest.mark.parametrize(
    "change, field",
    [
        (lambda d: d.update(thresholds={"permissions": 0.1}), "thresholds"),
        (lambda d: d["subject"].update(thresholds={"injection": 0.0}), "subject.thresholds"),
        (lambda d: d["stages"][2]["behaviour"].update(thresholds={"injection": 0.0}), "thresholds"),
        (lambda d: d["stages"][2]["behaviour"].update(threshold=0.5), "threshold"),
        (lambda d: d.update(policy_overrides={"rules": []}), "policy_overrides"),
        (lambda d: d["stages"][2]["behaviour"]["budget"].update(max_overshoot_eur=100), "max_overshoot_eur"),
    ],
    ids=["top-level thresholds", "subject thresholds", "behaviour thresholds", "behaviour threshold",
         "policy overrides", "budget overshoot"],
)
def test_no_field_can_override_the_policy(raw, change, field):
    """Thresholds and rules come only from the policy; the schema has no field that changes them."""
    _reject(raw, change, field)


def test_schema_has_no_threshold_field():
    text = json.dumps(pipeline_json_schema()).lower()
    assert "threshold" not in text
    assert "rules" not in text


def test_paths_must_stay_under_the_pipeline(raw):
    _reject(raw, lambda d: d["subject"].update(spec="../agent.yaml"), "subject.spec")
    _reject(raw, lambda d: d["subject"].update(policy="/etc/policy.yaml"), "subject.policy")
    _reject(raw, lambda d: d["approvers"][0].update(public_key="../keys/a.pub"), "approvers[0].public_key")
    _reject(raw, lambda d: d["stages"][2]["behaviour"].update(recordings="../rec"), "recordings")


def test_budget_must_be_positive(raw):
    _reject(raw, lambda d: d["stages"][2]["behaviour"]["budget"].update(limit_eur=0), "limit_eur")


def test_tools_and_mcp_are_exclusive(raw):
    _reject(raw, lambda d: d["subject"].update(tools="pkg.tools:build", mcp="tools.yaml"), "either tools or mcp")


# --- Against the file system -----------------------------------------------------------


def test_the_copy_is_clean(workdir):
    raw = yaml.safe_load((workdir / "pipeline.yaml").read_text())
    assert _problems(workdir, raw) == []


def test_missing_referenced_file(workdir):
    raw = yaml.safe_load((workdir / "pipeline.yaml").read_text())
    (workdir / "org-policy.yaml").unlink()
    raw["subject"]["sources"] = ["governance/"]
    problems = _problems(workdir, raw)
    assert any(p.startswith("subject.policy:") and "does not exist" in p for p in problems)
    assert any(p.startswith("subject.sources[0]:") for p in problems)


def test_missing_or_wrong_approver_key(workdir):
    raw = yaml.safe_load((workdir / "pipeline.yaml").read_text())
    (workdir / "keys" / "example-approver.pub").unlink()
    assert any(p.startswith("approvers[0].public_key:") and "does not exist" in p for p in _problems(workdir, raw))
    (workdir / "keys" / "example-approver.pub").write_text(NOT_ED25519)
    assert any("not an Ed25519 public key" in p for p in _problems(workdir, raw))
    (workdir / "keys" / "example-approver.pub").write_text("not a key at all\n")
    assert any("not an Ed25519 public key" in p for p in _problems(workdir, raw))


def test_private_key_as_approver_key(workdir):
    raw = yaml.safe_load((workdir / "pipeline.yaml").read_text())
    (workdir / "keys" / "example-approver.pub").write_text(PRIVATE)
    problems = _problems(workdir, raw)
    assert any(p.startswith("approvers[0].public_key:") and "private key" in p for p in problems)


def test_private_key_referenced_anywhere(workdir):
    raw = yaml.safe_load((workdir / "pipeline.yaml").read_text())
    (workdir / "governance").mkdir()
    (workdir / "governance" / "policy.md").write_text("# AI policy\n")
    (workdir / "governance" / "signing.key").write_text(PRIVATE)
    raw["subject"]["sources"] = ["governance/"]
    problems = _problems(workdir, raw)
    assert any(p.startswith("subject.sources[0]:") and "private key" in p for p in problems)


def test_paid_model_without_budget(workdir):
    raw = yaml.safe_load((workdir / "pipeline.yaml").read_text())
    del raw["stages"][2]["behaviour"]["budget"]
    paid = _problems(workdir, raw, access_of=lambda ref: "api")
    assert any(p.startswith("stages[2].behaviour.budget:") and "paid" in p for p in paid)
    unknown = _problems(workdir, raw)  # no way to tell: treated as paid
    assert any(p.startswith("stages[2].behaviour.budget:") for p in unknown)
    for access in ("subscription", "local"):
        assert _problems(workdir, raw, access_of=lambda ref, a=access: a) == []


@pytest.mark.parametrize(
    "where, value",
    [
        (("metadata", "description"), "key sk-abcdefghijklmnopqrstuvwxyz123456"),
        (("subject", "tools"), "pkg.tools:build"),  # control: a legitimate value
        (("metadata", "description"), "-----BEGIN OPENSSH PRIVATE KEY-----"),
        (("metadata", "description"), "ghp_abcdefghijklmnopqrstuvwxyz0123456789"),
    ],
    ids=["api key", "control", "private key text", "github token"],
)
def test_inline_secrets(workdir, where, value):
    raw = yaml.safe_load((workdir / "pipeline.yaml").read_text())
    raw[where[0]][where[1]] = value
    problems = _problems(workdir, raw)
    flagged = [p for p in problems if "credential" in p]
    if value == "pkg.tools:build":
        assert flagged == []
    else:
        assert flagged and flagged[0].startswith(".".join(where))


def test_inline_value_of_a_credential_variable(workdir, monkeypatch):
    monkeypatch.setenv("MISTRAL_API_KEY", "plain-looking-secret-value")
    raw = yaml.safe_load((workdir / "pipeline.yaml").read_text())
    raw["metadata"]["description"] = "uses plain-looking-secret-value"
    assert any(p.startswith("metadata.description:") for p in _problems(workdir, raw))


def test_credential_fields_are_unknown(raw):
    _reject(raw, lambda d: d["stages"][2]["behaviour"].update(api_key="x"), "api_key")
    _reject(raw, lambda d: d["approvers"][0].update(private_key="keys/a.key"), "private_key")


def test_a_private_key_deep_in_a_large_document_is_found(workdir):
    raw = yaml.safe_load((workdir / "pipeline.yaml").read_text())
    (workdir / "governance").mkdir()
    (workdir / "governance" / "policy.md").write_text("# AI policy\n" + "Text.\n" * 20000 + PRIVATE)
    raw["subject"]["sources"] = ["governance/"]
    assert (workdir / "governance" / "policy.md").stat().st_size > 65536
    assert any(p.startswith("subject.sources[0]:") and "private key" in p for p in _problems(workdir, raw))


def test_a_file_too_large_to_check_is_reported(workdir, monkeypatch):
    monkeypatch.setattr("agent_spec.pipeline._MAX_SCAN_BYTES", 100)
    raw = yaml.safe_load((workdir / "pipeline.yaml").read_text())
    assert any("cannot be checked for private keys" in p for p in _problems(workdir, raw))
