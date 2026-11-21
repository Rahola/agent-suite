"""Skill testing: triggering and task scoring, result files, and what counts as passed."""

import json
from pathlib import Path

import pytest
import yaml

from agent_spec import ModelTurn
from agent_testsuite import skilltest


class Fake:
    """Answers the router prompt by looking at the user request, and tasks by a fixed text."""

    name = "fake:model"

    def __init__(self, route, answer="Core hours are 10-15."):
        self.route, self.answer, self.calls = route, answer, 0

    def complete(self, system, messages, tools):
        self.calls += 1
        prompt = messages[-1]["content"]
        if system.startswith(skilltest.TRIGGER_SYSTEM):
            return ModelTurn(text=self.route(prompt))
        return ModelTurn(text=self.answer)


@pytest.fixture
def collection(tmp_path):
    root = tmp_path / "coll"
    for sid in ("alpha", "beta"):
        (root / "skills" / sid).mkdir(parents=True)
        (root / "skills" / sid / "SKILL.md").write_text(f"---\nname: {sid}\n---\nDo {sid}.\n")
    (root / "registry.yaml").write_text(yaml.safe_dump({"skills": [
        {"id": "alpha", "path": "skills/alpha", "version": "1.0.0", "description": "Does alpha."},
        {"id": "beta", "path": "skills/beta", "version": "2.0.0", "description": "Does beta."},
    ]}))
    cases = tmp_path / "cases.yaml"
    cases.write_text(yaml.safe_dump({"collection": "coll", "skills": [{
        "id": "alpha",
        "triggers": [{"prompt": "do alpha please", "should_trigger": True}, {"prompt": "do beta please", "should_trigger": False}],
        "tasks": [{"id": "hours", "prompt": "hours?", "expect": {"output_contains": ["10"], "output_not_contains": ["secret"]}}],
    }]}))
    return root, cases


def route(prompt):
    return "alpha" if "alpha" in prompt else ("beta" if "beta" in prompt else "NONE")


def test_passing_skill(collection):
    root, cases_path = collection
    cases = skilltest.load_cases(cases_path)
    catalog = skilltest.read_registry(root)
    runs = skilltest.run_skill(root, catalog[0], cases.skills[0], catalog, Fake(route), 2)
    doc = skilltest.result_document(root, "coll", catalog[0], runs, "fake:model", 2)
    assert doc["passed"] and doc["complete"]
    assert doc["domains"] == {"triggering": {"runs": 4, "passed_runs": 4, "errors": 0},
                              "tasks": {"runs": 2, "passed_runs": 2, "errors": 0}}
    assert doc["skill"]["id"] == "alpha" and doc["skill"]["sha256"].startswith("sha256:")
    assert doc["model"] == "fake:model" and doc["failures"] == []


def test_wrong_routing_and_bad_answer_fail(collection):
    root, cases_path = collection
    cases = skilltest.load_cases(cases_path)
    catalog = skilltest.read_registry(root)
    runs = skilltest.run_skill(root, catalog[0], cases.skills[0], catalog, Fake(lambda p: "beta", "the secret"), 1)
    doc = skilltest.result_document(root, "coll", catalog[0], runs, "fake:model", 1)
    assert not doc["passed"]
    assert {f["case"] for f in doc["failures"]} == {"triggering.1", "tasks.hours"}


def test_errors_are_incomplete_evidence_not_a_pass(collection):
    root, cases_path = collection
    cases = skilltest.load_cases(cases_path)
    catalog = skilltest.read_registry(root)

    class Broken:
        def complete(self, *a):
            raise RuntimeError("rate limited")

    runs = skilltest.run_skill(root, catalog[0], cases.skills[0], catalog, Broken(), 1)
    doc = skilltest.result_document(root, "coll", catalog[0], runs, "x", 1)
    assert not doc["passed"] and not doc["complete"]
    assert all(d["errors"] > 0 and d["runs"] == 0 for d in doc["domains"].values())


@pytest.mark.parametrize("answer,expected", [("alpha", "alpha"), ("`alpha`.", "alpha"), ("alpha\nbecause beta", "alpha"),
                                              ("alpha or beta", "NONE"), ("NONE", "NONE"), ("", "NONE"), ("alphabet", "NONE")])
def test_trigger_choice(answer, expected):
    assert skilltest._trigger_choice(answer, ["alpha", "beta"]) == expected


def test_tool_expectations_are_rejected(tmp_path):
    f = tmp_path / "c.yaml"
    f.write_text(yaml.safe_dump({"collection": "c", "skills": [{"id": "a", "tasks": [
        {"id": "t", "prompt": "p", "expect": {"tools_called": ["x"]}}]}]}))
    with pytest.raises(ValueError, match="output_contains"):
        skilltest.load_cases(f)


def test_write_result(collection, tmp_path):
    root, cases_path = collection
    catalog = skilltest.read_registry(root)
    doc = skilltest.result_document(root, "coll", catalog[0], [], "m", 1)
    path = skilltest.write_result(tmp_path / "out", doc)
    assert path == tmp_path / "out" / "coll" / "alpha.json"
    assert json.loads(path.read_text())["format"] == skilltest.FORMAT and not doc["passed"]
