import pytest

from agent_testsuite.cli import main


def test_init_writes_a_valid_template(capsys, tmp_path, example_path):
    out = tmp_path / "gov" / "policy.yaml"
    assert main(["policy", "init", "--out", str(out)]) == 0
    assert main(["validate", str(out)]) == 0
    assert "11 rule(s), 6 manual" in capsys.readouterr().out
    assert main(["lint", str(example_path), "--policy", str(out)]) == 0
    assert main(["test", str(example_path), "--policy", str(out)]) == 0
    with pytest.raises(SystemExit, match="exists; use --force"):
        main(["policy", "init", "--out", str(out)])
    assert main(["policy", "init", "--out", str(out), "--force"]) == 0
    capsys.readouterr()


def test_sources_check(capsys, tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "policy.md").write_text("Agents must not delete records.\nOutbound mail needs\nhuman approval.\n")
    (docs / "notes.pdf").write_bytes(b"%PDF-binary")  # ignored: not text
    good = tmp_path / "good.yaml"
    good.write_text("""
apiVersion: agent-suite/v0.1
kind: Policy
metadata: {name: p, owner: o, version: "1"}
rules:
  - {id: A, title: t, check: forbid_tools, tools: ["delete_*"], source: "s1", quote: "Agents must not delete records."}
  - {id: B, title: t, check: require_approval, tools: ["send_*"], source: "s2", quote: "Outbound mail needs human approval."}
  - {id: C, title: t, check: manual}
""")
    assert main(["policy", "sources", str(good), "--sources", str(docs)]) == 0
    out = capsys.readouterr().out
    assert "3 rule(s): 2 automated, 1 manual; 2 with a quote; 1 document(s) read" in out and "ok: every quote" in out

    assert main(["policy", "sources", str(good), "--sources", str(docs), "--strict"]) == 1
    out = capsys.readouterr().out
    assert "FAIL C: no_source" in out and "warn" not in out

    bad = tmp_path / "bad.yaml"
    bad.write_text(good.read_text().replace("Agents must not delete records.", "Agents shall never delete anything."))
    assert main(["policy", "sources", str(bad), "--sources", str(docs / "policy.md")]) == 1
    assert "FAIL A: quote_not_found" in capsys.readouterr().out

    with pytest.raises(SystemExit, match="source not found"):
        main(["policy", "sources", str(good), "--sources", str(tmp_path / "nope")])
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(SystemExit, match="convert PDF or Word"):
        main(["policy", "sources", str(good), "--sources", str(empty)])
