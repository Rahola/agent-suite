"""Shared fixtures: a copy of the example pipeline outside the repository, a key, and helpers."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from agent_factory.attest import keygen
from agent_pipeline import static
from agent_pipeline.runner import run
from agent_pipeline.cli import main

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
    # The example's approver key has no private half; the copy gets one whose private key the tests hold.
    approver_key, approver_pub = keygen(tmp_path / "approver")
    shutil.copyfile(approver_pub, src / "keys/example-approver.pub")
    return {"pipeline": src / "pipeline.example.yaml", "src": src, "run": tmp_path / "run", "key": key, "pub": pub,
            "approver": "Example Approver", "approver_key": approver_key}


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


def _approve(work, stage: str = "spec", **kw) -> int:
    """`agent-pipeline approve` as the listed test approver. The next run records it."""
    args = ["approve", str(work["run"]), "--stage", stage, "--by", kw.pop("by", work["approver"]),
            "--key", str(kw.pop("key", work["approver_key"]))]
    for name, value in kw.items():
        args += [f"--{name}", str(value)]
    return main(args)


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
