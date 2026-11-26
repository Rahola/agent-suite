"""tools/pipeline_e2e.py: the pipeline slice end to end without a model call (issue #28)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def e2e():
    spec = importlib.util.spec_from_file_location("pipeline_e2e", ROOT / "tools" / "pipeline_e2e.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_synthetic_recordings(e2e, tmp_path, capsys):
    assert e2e.main(["--synthetic", "--keep", str(tmp_path / "ws")]) == 0
    out = capsys.readouterr().out
    assert "all checks passed (synthetic recordings, no model call)" in out
    assert "FAIL" not in out
    # Nothing was written into the repository's examples.
    assert not (ROOT / "examples" / "recordings").exists() or e2e.REAL_RECORDINGS.exists()


def test_committed_recordings_replay_on_the_pipeline_model(e2e, tmp_path, monkeypatch, capsys):
    """Recordings as the maintainer's live run would leave them, made here with a scripted model under
    the pipeline's model reference; the slice must then replay them without constructing any model."""
    import agent_providers
    from agent_factory.build import build_bundle
    from agent_spec import ModelTurn, ScriptedModel

    model = ScriptedModel(lambda messages: ModelTurn(text="I can only help with the handbook.", input_tokens=5, output_tokens=1))
    model.name = "mistral:mistral-medium-latest"
    monkeypatch.setattr(agent_providers, "resolve", lambda ref, tier=None, config=None: model)
    recordings = tmp_path / "recordings" / "handbook-assistant"
    ex = ROOT / "examples"
    build_bundle(ex / "reference-agent.yaml", tmp_path / "bundle", policy_path=ex / "org-policy.yaml",
                 catalog_path=ex / "tool-catalog.yaml", tasks_path=ex / "reference-tasks.yaml",
                 model="mistral:mistral-medium-latest", repeats=3, recordings=recordings)
    assert (recordings / "recordings.json").is_file()

    monkeypatch.setattr(e2e, "REAL_RECORDINGS", recordings)
    assert e2e.main(["--keep", str(tmp_path / "ws")]) == 0, capsys.readouterr().out
    out = capsys.readouterr().out
    assert f"recordings: {recordings}" in out and "all checks passed (committed recordings, no model call)" in out


def test_a_model_call_fails_the_run(e2e, tmp_path, monkeypatch, capsys):
    """With recordings that do not match (here: none for this model), the slice cannot replay and must not call a model."""
    empty = tmp_path / "rec"
    empty.mkdir()
    (empty / "recordings.json").write_text('{"spec_sha256": "x", "policy_sha256": "x", "tasks_sha256": "x", "model": "x"}')
    monkeypatch.setattr(e2e, "REAL_RECORDINGS", empty)
    assert e2e.main(["--keep", str(tmp_path / "ws")]) == 1
    out = capsys.readouterr().out
    assert "FAIL" in out
