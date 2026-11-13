from pathlib import Path

import pytest

from agent_spec import load_spec

ROOT = Path(__file__).resolve().parent


@pytest.fixture
def repo_root():
    return ROOT


@pytest.fixture
def example_path():
    return ROOT / "examples" / "reference-agent.yaml"


@pytest.fixture
def spec(example_path):
    return load_spec(example_path)
