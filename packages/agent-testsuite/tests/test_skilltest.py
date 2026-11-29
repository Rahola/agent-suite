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

    def __init__(self, route, answer="Core hours are 10-15.", baseline="I do not know."):
        self.route, self.answer, self.baseline, self.calls = route, answer, baseline, 0

    def complete(self, system, messages, tools):
        self.calls += 1
        prompt = messages[-1]["content"]
        if system.startswith(skilltest.TRIGGER_SYSTEM):
            return ModelTurn(text=self.route(prompt))
        if system == skilltest.BASELINE_SYSTEM:
            return ModelTurn(text=self.baseline)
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
    # without the skill the task fails every time: the skill adds 100 points and the case discriminates
    assert doc["baseline"] == {"runs": 2, "passed_runs": 0, "errors": 0} and doc["uplift"] == 1.0
    assert doc["non_discriminating"] == []
    from agent_spec import SkillResult

    SkillResult.model_validate(doc)  # the contract the skill catalog reads (agent_spec.records)


def test_a_task_the_bare_model_passes_does_not_discriminate(collection):
    root, cases_path = collection
    cases = skilltest.load_cases(cases_path)
    catalog = skilltest.read_registry(root)
    runs = skilltest.run_skill(root, catalog[0], cases.skills[0], catalog, Fake(route, baseline="Core hours are 10-15."), 2)
    doc = skilltest.result_document(root, "coll", catalog[0], runs, "fake:model", 2)
    assert doc["passed"] and doc["uplift"] == 0.0 and doc["non_discriminating"] == ["tasks.hours"]
    assert all(f["domain"] != "baseline" for f in doc["failures"])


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
    assert path == tmp_path / "out" / "coll" / "alpha@m.json"
    assert json.loads(path.read_text())["format"] == skilltest.FORMAT and not doc["passed"]


def test_digest_covers_the_whole_skill_but_not_evals(collection):
    root, _ = collection
    d = root / "skills" / "alpha"
    before = skilltest.skill_digest(d)
    (d / "evals").mkdir()
    (d / "evals" / "case.yaml").write_text("x")
    (d / "__pycache__").mkdir()
    (d / "__pycache__" / "x.pyc").write_text("x")
    assert skilltest.skill_digest(d) == before  # development files are not part of the skill
    (d / "references").mkdir()
    (d / "references" / "r.md").write_text("new")
    assert skilltest.skill_digest(d) != before  # a reference changes what the skill does
    (d / "SKILL.md").write_text("changed")
    assert skilltest.skill_digest(d) != before


def test_package_is_reproducible_and_matches_the_digest(collection, tmp_path):
    import zipfile

    root, _ = collection
    d = root / "skills" / "alpha"
    (d / "evals").mkdir()
    (d / "evals" / "case.yaml").write_text("x")
    (d / "references").mkdir()
    (d / "references" / "r.md").write_text("ref")
    a, b = tmp_path / "a.zip", tmp_path / "b.zip"
    digest = skilltest.package_skill(d, "alpha", a)
    skilltest.package_skill(d, "alpha", b)
    assert a.read_bytes() == b.read_bytes() and digest == skilltest.skill_digest(d)
    assert zipfile.ZipFile(a).namelist() == ["alpha/SKILL.md", "alpha/references/r.md"]
