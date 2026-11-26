"""Shared fixtures: a copy of the example pipeline outside the repository, a key, and helpers."""

from __future__ import annotations

import shutil
from datetime import datetime, timezone
from pathlib import Path

import pytest

from agent_factory.attest import keygen
from agent_pipeline import static
from agent_pipeline.runner import run
from agent_pipeline.signing import LedgerSigner
from agent_spec.ledger import Approval, digest, record_approval

EXAMPLES = Path(__file__).resolve().parents[3] / "examples"
FILES = ["pipeline.example.yaml", "reference-agent.yaml", "org-policy.yaml", "tool-catalog.yaml",
         "reference-tasks.yaml", "keys/example-approver.pub"]


@pytest.fixture
def work(tmp_path):
    """A copy of the example pipeline and its inputs, a run directory and a key, all outside the repository."""
    src = tmp_path / "src"
    for name in FILES:
        (src / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(EXAMPLES / name, src / name)
    key, pub = keygen(tmp_path / "keys")
    return {"pipeline": src / "pipeline.example.yaml", "src": src, "run": tmp_path / "run", "key": key, "pub": pub}


def _go(work, **kw):
    return run(work["pipeline"], work["run"], work["key"], **kw)


def _edit(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def _counting():
    calls = []

    def checks(pipeline, base, approved):
        calls.append(approved)
        return static.run_checks(pipeline, base, approved)

    return calls, checks


def _approve(work) -> None:
    """Stand-in for `agent-pipeline approve` (#27): record an approval and re-sign the ledger."""
    signer = LedgerSigner(work["key"])
    ledger = signer.open(work["run"])
    approval = Approval(by="Example Approver", keyid="ed25519:test", signature="test", at=datetime.now(timezone.utc),
                        approved=[digest("reference-agent.yaml", work["src"])])
    record_approval(ledger, "static", approval)
    ledger.status = "running"
    signer.save(ledger, work["run"])




@pytest.fixture
def go():
    return _go


@pytest.fixture
def edit():
    return _edit


@pytest.fixture
def counting():
    return _counting


@pytest.fixture
def approve():
    return _approve
