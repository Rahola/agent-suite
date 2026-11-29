"""The commands that live in agent-factory until S5d but whose code is in agent-ops (ADR 0020)."""


def test_commands_that_need_agent_ops_say_how_to_install_it(tmp_path, monkeypatch, capsys):
    """agentsuite-factory cannot declare agentsuite-ops (it depends on the factory); until S5d, say what to install."""
    import sys

    from agent_factory.cli import main

    monkeypatch.setitem(sys.modules, "agent_ops", None)  # as if agentsuite-ops were not installed
    assert main(["registry", "list", "--registry", str(tmp_path)]) == 1
    assert "`agent-factory registry` needs agentsuite-ops: pip install agentsuite-ops" in capsys.readouterr().err
