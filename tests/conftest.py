from pathlib import Path

import pytest

from agent_suite.spec import load_spec

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = ROOT / "examples" / "reference-agent.yaml"


@pytest.fixture
def spec():
    return load_spec(EXAMPLE)
