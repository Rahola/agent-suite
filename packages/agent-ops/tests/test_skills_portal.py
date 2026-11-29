import json
import zipfile
from pathlib import Path

import pytest
import yaml

from agent_ops import skills_portal as sp
from agent_testsuite import skill_digest
from agent_factory.cli import main as factory
from agent_ops.cli import main

ROOT = Path(__file__).resolve().parents[3]
CF = {"account_id": "0" * 32, "zone_id": "f" * 32, "team_name": "example-team", "allow": ["you@example.com"]}


@pytest.fixture(scope="module")
def bundles(tmp_path_factory):
    base = tmp_path_factory.mktemp("bundles")
    assert factory(["build", str(ROOT / "examples" / "reference-agent.yaml"), "--out", str(base / "handbook")]) == 0
    return base


def write_farm(tmp_path, bundles, **changes):
    data = {"name": "home", "domain": "example.dev", "cloudflare": dict(CF),
            "agents": [{"bundle": str(bundles / "handbook"), "hostname": "handbook", "model": "mistral:mistral-small-latest",
                        "pass_env": ["MISTRAL_API_KEY"]}]}
    data.update(changes)
    path = tmp_path / "farm.yaml"
    path.write_text(yaml.safe_dump(data))
    return path


def digest(root: Path, sid: str) -> str:
    return skill_digest(root / "skills" / sid)


@pytest.fixture
def collection(tmp_path):
    root = tmp_path / "coll"
    for sid in ("alpha", "beta", "gamma", "delta", "eps"):
        (root / "skills" / sid).mkdir(parents=True)
        (root / "skills" / sid / "SKILL.md").write_text(f"{sid}\n")
    entries = [{"id": s, "path": f"skills/{s}", "version": "1.0.0", "category": "x", "agents": ["claude-code"],
                "description": f"Does <{s}> & more."} for s in ("alpha", "beta", "gamma", "delta", "eps")]
    (root / "registry.yaml").write_text(yaml.safe_dump({"skills": entries}))
    return root


def result(root, sid, model="m:x", **changes):
    doc = {"format": sp.RESULT_FORMAT, "collection": "coll", "skill": {"id": sid, "version": "1.0.0", "sha256": digest(root, sid)},
           "model": model, "repeats": 3, "threshold": 1.0, "date": "2026-11-21T20:00:00+00:00", "passed": True, "complete": True,
           "domains": {"triggering": {"runs": 3, "passed_runs": 3, "errors": 0}, "tasks": {"runs": 3, "passed_runs": 3, "errors": 0}},
           "baseline": {"runs": 3, "passed_runs": 1, "errors": 0}, "uplift": 0.6667, "non_discriminating": [], "failures": []}
    doc.update(changes)
    return doc


def write_results(tmp_path, docs):
    for doc in docs:
        f = tmp_path / "results" / "coll" / f"{doc['skill']['id']}@{doc['model'].replace(':', '-')}.json"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(doc))
    return tmp_path / "results"


def states(root, results):
    cat = sp.load_catalog([{"name": "coll", "path": str(root)}], results)
    return {s["id"]: s["evidence"]["state"] for s in cat}


def test_only_a_complete_passing_run_on_the_current_skill_counts(collection, tmp_path):
    alpha = result(collection, "alpha")
    beta = result(collection, "beta", passed=False, failures=[{"case": "tasks.t", "repeat": 1, "detail": "answer lacks 'x'"}])
    gamma = result(collection, "gamma")
    gamma["skill"]["sha256"] = "sha256:old"  # the skill's files changed after the run
    delta = result(collection, "delta")
    delta["skill"]["version"] = "0.9.0"
    eps = result(collection, "eps", complete=False, passed=False)
    results = write_results(tmp_path, [alpha, beta, gamma, delta, eps])
    assert states(collection, results) == {"alpha": "passed", "beta": "failed", "gamma": "stale", "delta": "stale", "eps": "incomplete"}
    assert set(states(collection, None).values()) == {"untested"}


def test_a_changed_reference_makes_the_evidence_stale(collection, tmp_path):
    results = write_results(tmp_path, [result(collection, "alpha")])
    assert states(collection, results)["alpha"] == "passed"
    (collection / "skills" / "alpha" / "references").mkdir()
    (collection / "skills" / "alpha" / "references" / "r.md").write_text("new")
    assert states(collection, results)["alpha"] == "stale"


def test_the_weakest_model_decides_the_badge(collection, tmp_path):
    results = write_results(tmp_path, [result(collection, "alpha", model="m:small"), result(collection, "alpha", model="m:large", passed=False)])
    cat = sp.load_catalog([{"name": "coll", "path": str(collection)}], results)
    alpha = next(s for s in cat if s["id"] == "alpha")
    assert alpha["evidence"]["state"] == "failed" and [m["state"] for m in alpha["evidence"]["models"]] == ["failed", "passed"]


def test_uplift_and_non_discriminating_cases_are_shown(collection, tmp_path):
    results = write_results(tmp_path, [result(collection, "alpha", uplift=0.0, baseline={"runs": 3, "passed_runs": 3, "errors": 0},
                                              non_discriminating=["tasks.hours"])])
    cols = [{"name": "coll", "path": str(collection)}]
    page = sp.skills_page(sp.load_catalog(cols, results), cols, 0)
    assert "3/3 with the skill, 3/3 without" in page and "no uplift measured" in page and "Also passed without the skill: tasks.hours" in page
    good = sp.skills_page(sp.load_catalog(cols, write_results(tmp_path, [result(collection, "alpha")])), cols, 0)
    assert "+67 points" in good


def test_a_registry_claim_is_not_evidence(collection):
    # the registry lists agents the skill installs into; that never makes a skill passed
    assert states(collection, None)["alpha"] == "untested"


def test_page_escapes_and_shows_the_evidence(collection, tmp_path):
    results = write_results(tmp_path, [result(collection, "alpha"), result(collection, "beta", passed=False,
                             failures=[{"case": "<b>x</b>", "repeat": 1, "detail": "<script>1</script>"}])])
    cols = [{"name": "coll", "path": str(collection), "repo": "https://example.com/r"}]
    page = sp.skills_page(sp.load_catalog(cols, results), cols, agents=2)
    assert "<script>1</script>" not in page and "&lt;script&gt;1&lt;/script&gt;" in page
    assert "Does &lt;alpha&gt; &amp; more." in page
    assert "Triggering 3/3" in page and "Not tested yet" in page and "Failed" in page and "Changed since last run" not in page
    assert "git clone" not in page  # the collection is not marked public
    assert 'href="agents.html"' in page and "2 running agent(s)" in page


def test_clone_commands_only_for_public_collections(collection):
    cols = [{"name": "open", "path": str(collection), "repo": "https://github.com/x/open", "public": True},
            {"name": "closed", "path": str(collection), "repo": "https://github.com/x/closed"}]
    page = sp.skills_page(sp.load_catalog(cols, None), cols, 0)
    assert "git clone https://github.com/x/open" in page and "x/closed" not in page


def test_downloads_are_the_tested_files(collection, tmp_path):
    (collection / "skills" / "alpha" / "evals").mkdir()
    (collection / "skills" / "alpha" / "evals" / "c.yaml").write_text("x")
    results = write_results(tmp_path, [result(collection, "alpha")])
    cols = [{"name": "coll", "path": str(collection)}]
    cat = sp.load_catalog(cols, results, tmp_path / "dl")
    alpha = next(s for s in cat if s["id"] == "alpha")
    zip_path = tmp_path / "dl" / alpha["download"]["file"]
    assert zipfile.ZipFile(zip_path).namelist() == ["alpha/SKILL.md"] and alpha["evidence"]["state"] == "passed"
    page = sp.skills_page(cat, cols, 0)
    assert 'href="downloads/coll/alpha-1.0.0.zip"' in page and alpha["download"]["sha256"][:19] in page and "unzip" in page


def test_missing_registry_and_bad_result(collection, tmp_path):
    with pytest.raises(sp.FactoryError, match="no registry.yaml"):
        sp.load_catalog([{"name": "c", "path": str(tmp_path / "nothing")}], None)
    bad = tmp_path / "results" / "coll"
    bad.mkdir(parents=True)
    (bad / "alpha@m.json").write_text('{"format": "agent-suite/skill-result-v0.1"}')
    with pytest.raises(sp.FactoryError, match="not a skill result"):
        sp.load_catalog([{"name": "coll", "path": str(collection)}], tmp_path / "results")


def test_cli_writes_the_catalog(collection, tmp_path, capsys):
    results = write_results(tmp_path, [result(collection, "alpha")])
    out = tmp_path / "portal" / "index.html"
    assert main(["skills", "portal", "--collection", f"coll={collection},repo=https://github.com/x/c,public", "--results", str(results),
                 "--downloads", str(tmp_path / "portal" / "downloads"), "--out", str(out)]) == 0
    assert "5 skill(s), 1 passed" in capsys.readouterr().out
    page = out.read_text()
    assert "alpha" in page and "git clone https://github.com/x/c" in page and 'href="downloads/coll/alpha-1.0.0.zip"' in page
    assert (tmp_path / "portal" / "downloads" / "coll" / "alpha-1.0.0.zip").is_file()
    assert main(["skills", "portal", "--collection", "broken", "--out", str(out)]) == 1


def test_farm_writes_both_pages_when_skills_are_configured(tmp_path, bundles, collection):
    results = write_results(tmp_path, [result(collection, "alpha")])
    farm_yaml = write_farm(tmp_path, bundles, skills={"collections": [{"name": "coll", "path": str(collection), "public": False}], "results": str(results)})
    out = tmp_path / "farm"
    assert main(["farm", "render", str(farm_yaml), "--out", str(out)]) == 0
    index, agents = (out / "portal" / "index.html").read_text(), (out / "portal" / "agents.html").read_text()
    assert "Skills for your agents" in index and "Triggering 3/3" in index and "downloads/coll/alpha-1.0.0.zip" in index
    assert (out / "portal" / "downloads" / "coll" / "alpha-1.0.0.zip").is_file()
    assert "handbook-assistant" in agents and 'aria-current="page">Agents' in agents


def test_farm_without_skills_keeps_the_agent_page_as_front_page(tmp_path, bundles):
    out = tmp_path / "farm"
    assert main(["farm", "render", str(write_farm(tmp_path, bundles)), "--out", str(out)]) == 0
    assert "handbook-assistant" in (out / "portal" / "index.html").read_text() and not (out / "portal" / "agents.html").exists()


def test_farm_rejects_a_bad_skills_section(tmp_path, bundles, capsys):
    assert main(["farm", "render", str(write_farm(tmp_path, bundles, skills={"collections": []})), "--out", str(tmp_path / "f")]) == 1
    assert "skills.collections: list at least one" in capsys.readouterr().err
