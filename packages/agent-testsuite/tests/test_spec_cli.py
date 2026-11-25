import json

import pytest
import yaml

from agent_testsuite.cli import main


@pytest.fixture
def variant(tmp_path, example_path):
    def make(name, fn):
        data = yaml.safe_load(example_path.read_text())
        fn(data)
        path = tmp_path / name
        path.write_text(yaml.safe_dump(data))
        return str(path)

    return make


def test_spec_init(capsys, tmp_path):
    out = tmp_path / "agents" / "hr.yaml"
    assert main(["spec", "init", "--name", "hr-helper", "--out", str(out)]) == 0
    assert main(["validate", str(out)]) == 0
    assert "ok: hr-helper" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="exists; use --force"):
        main(["spec", "init", "--out", str(out)])


def test_spec_diff_gates_on_widening(capsys, example_path, variant):
    same = variant("same.yaml", lambda d: None)
    narrower = variant("narrow.yaml", lambda d: d["budgets"].update(max_steps=4))
    wider = variant("wide.yaml", lambda d: (d["tools"].append({"name": "delete_document"}), d["budgets"].update(max_steps=4)))

    assert main(["spec", "diff", str(example_path), same]) == 0
    assert "no changes" in capsys.readouterr().out
    assert main(["spec", "diff", str(example_path), narrower]) == 0
    assert "NARROWING  budgets.max_steps" in capsys.readouterr().out

    assert main(["spec", "diff", str(example_path), wider]) == 1
    out = capsys.readouterr().out
    assert "WIDENING   tools[3]: grants new tool `delete_document`" in out and "need a person's approval" in out
    assert main(["spec", "diff", str(example_path), wider, "--allow-widening"]) == 0
    capsys.readouterr()

    assert main(["spec", "diff", str(example_path), wider, "--format", "json"]) == 1
    data = json.loads(capsys.readouterr().out)
    assert data["widening"] is True and {c["kind"] for c in data["changes"]} == {"widening", "narrowing"}


def test_catalog_export_and_lint(capsys, tmp_path, example_path, repo_root, variant, monkeypatch):
    monkeypatch.delenv("AGENT_SUITE_POLICY", raising=False)
    out = tmp_path / "tools.yaml"
    assert main(["catalog", str(example_path), "--out", str(out)]) == 0
    assert main(["validate", str(out)]) == 0
    assert "tool catalog handbook-assistant-tools, 4 tool(s)" in capsys.readouterr().out
    assert yaml.safe_load(out.read_text()) | {"metadata": 0} == yaml.safe_load((repo_root / "examples/tool-catalog.yaml").read_text()) | {"metadata": 0}

    assert main(["lint", str(example_path), "--catalog", str(out)]) == 0
    assert "complies with catalog handbook-assistant-tools" in capsys.readouterr().out

    bad = variant("bad.yaml", lambda d: d["tools"].append({"name": "pay_invoice"}))
    policy = str(repo_root / "examples" / "org-policy.yaml")
    assert main(["lint", bad, "--catalog", str(out), "--policy", policy, "--format", "json"]) == 1
    data = json.loads(capsys.readouterr().out)
    assert [v["rule_id"] for v in data["violations"]] == ["CATALOG-unknown-tool"]

    with pytest.raises(SystemExit, match="lint needs --policy"):
        main(["lint", str(example_path)])


def test_schema_prints_the_run_ledger_schema(capsys):
    assert main(["schema", "--kind", "run"]) == 0
    schema = json.loads(capsys.readouterr().out)
    assert schema["title"] == "Run ledger v0.1"
    assert schema["properties"]["format"]["const"] == "agent-suite/run-v0.1"


def test_schema_prints_the_pipeline_schema(capsys):
    assert main(["schema", "--kind", "pipeline"]) == 0
    assert json.loads(capsys.readouterr().out)["title"] == "Pipeline v0.1"


def test_validate_recognises_a_pipeline(capsys, repo_root):
    assert main(["validate", str(repo_root / "examples/pipeline.example.yaml")]) == 0
    assert "ok: pipeline handbook-assistant, stages static → build → behaviour" in capsys.readouterr().out


def test_validate_reports_pipeline_problems(capsys, tmp_path, repo_root):
    data = yaml.safe_load((repo_root / "examples/pipeline.example.yaml").read_text())
    path = tmp_path / "pipeline.yaml"  # the files it names are not next to it
    path.write_text(yaml.safe_dump(data))
    assert main(["validate", str(path)]) == 1
    err = capsys.readouterr().err
    assert "subject.spec: reference-agent.yaml does not exist" in err
    assert "approvers[0].public_key" in err

    data["stages"].reverse()
    path.write_text(yaml.safe_dump(data))
    with pytest.raises(SystemExit, match="stages must be in the order"):
        main(["validate", str(path)])
