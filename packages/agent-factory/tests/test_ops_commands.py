"""The old command names (ADR 0020 S5d): agent-factory farm / registry / skills / approvals hand over to agent-ops."""

import re
import sys

import pytest

from agent_factory.cli import main as factory
from agent_ops.cli import main as ops


@pytest.mark.parametrize("argv", [["registry", "list"], ["registry", "remove", "nobody"]])
def test_an_old_name_runs_the_agent_ops_command_with_the_same_output_and_exit_code(argv, tmp_path, capsys):
    argv = [*argv, "--registry", str(tmp_path)]
    expected = ops(argv)
    out = capsys.readouterr().out
    assert factory(argv) == expected
    captured = capsys.readouterr()
    assert captured.out == out
    assert re.search(rf"`agent-factory {argv[0]}` is now `agent-ops {argv[0]}`; the old name works until agentsuite \d+\.\d+", captured.err)


def test_the_old_names_are_listed_in_help_with_the_same_release_as_the_note(tmp_path, capsys):
    with pytest.raises(SystemExit):
        factory(["--help"])
    help_text = capsys.readouterr().out
    assert "moved: use `agent-ops farm`" in help_text
    factory(["registry", "list", "--registry", str(tmp_path)])
    note = capsys.readouterr().err
    until = re.findall(r"until agentsuite (\d+\.\d+)", re.sub(r"\s+", " ", help_text))
    assert until and set(until) == set(re.findall(r"until agentsuite (\d+\.\d+)", note))  # one constant: ALIAS_UNTIL


def test_commands_that_need_agent_ops_say_how_to_install_it(tmp_path, monkeypatch, capsys):
    """agentsuite-factory cannot declare agentsuite-ops (it depends on the factory), so say what to install."""
    monkeypatch.setitem(sys.modules, "agent_ops", None)  # as if agentsuite-ops were not installed
    assert factory(["registry", "list", "--registry", str(tmp_path)]) == 1
    assert "`agent-factory registry` needs agentsuite-ops: pip install agentsuite-ops" in capsys.readouterr().err
