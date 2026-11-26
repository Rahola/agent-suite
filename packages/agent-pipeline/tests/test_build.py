"""Issue #25: stage 5, build and gate, on the path without a model.

No network and no model: the build runs the harness domains only.
"""

from __future__ import annotations

import pytest
import yaml

from agent_factory.build import build_bundle
from agent_pipeline import build
from agent_pipeline.runner import EXIT_DONE, EXIT_FAILED, EXIT_USAGE, EXIT_WAITING
from agent_pipeline.signing import verified_ledger
from agent_spec import load_manifest, verify_bundle


def without_behaviour(work) -> None:
    """The example pipeline with only static and build."""
    path = work["pipeline"]
    text = path.read_text(encoding="utf-8")
    path.write_text(text[: text.index("  - behaviour:")], encoding="utf-8")


def approved(work, go, approve) -> None:
    """The static checks pass and the spec approval is signed; the next run records it and goes on to build."""
    assert go(work).code == EXIT_WAITING
    assert approve(work) == 0


def spy():
    calls = []

    def build_fn(**kwargs):
        calls.append(kwargs)
        return build_bundle(**kwargs)

    return calls, build_fn


def test_approved_reference_agent_builds_and_the_digest_matches_verify(work, go, approve):
    without_behaviour(work)
    approved(work, go, approve)
    result = go(work)
    assert result.code == EXIT_DONE, result.lines
    ledger = verified_ledger(work["run"])
    assert ledger.status == "done"
    rev = ledger.latest("build")
    assert (rev.revision, rev.status) == (1, "passed")
    bundle = work["run"] / rev.outputs[0].path
    assert rev.outputs[0].base == "run" and bundle.is_dir()
    assert verify_bundle(bundle) == []
    digest = load_manifest(bundle)["digest"]
    assert f"bundle digest {digest}" in rev.checks[0].findings and digest in rev.note
    assert rev.checks[1].command.startswith("agent-factory verify") and rev.checks[1].exit == 0
    assert set(rev.results) == {"permissions", "budgets"}
    assert all(r.runs > 0 and r.passed == r.runs and r.threshold == 1.0 for r in rev.results.values())
    assert {i.path for i in rev.inputs} >= {"pipeline.example.yaml", "reference-agent.yaml", "org-policy.yaml",
                                            "tool-catalog.yaml", "reference-tasks.yaml"}


def test_with_a_behaviour_stage_build_waits_for_what_the_model_run_needs(work, go, approve, monkeypatch, tmp_path):
    """The example's model is a paid API model with no price set here: the harness check passes without a
    model, then the combined build --model call does not start, and nothing is recorded for either stage."""
    import agent_providers

    monkeypatch.setattr(agent_providers, "resolve", lambda *a, **k: pytest.fail("a model was constructed"))
    monkeypatch.setenv("AGENT_SUITE_PROVIDERS", str(_empty_providers(tmp_path)))
    approved(work, go, approve)
    calls, build_fn = spy()
    result = go(work, build_fn=build_fn)
    assert result.code == EXIT_USAGE
    assert any("needs a price for 'mistral-medium-latest'" in line for line in result.lines)
    assert [c.get("model") for c in calls] == [None]  # only the harness check, without a model
    ledger = verified_ledger(work["run"])
    assert ledger.latest("build") is None and ledger.latest("behaviour") is None and ledger.status == "running"


def _empty_providers(tmp_path):
    path = tmp_path / "providers.yaml"
    path.write_text("profiles: {}\n", encoding="utf-8")
    return path


def test_without_spec_approval_build_does_not_start(work, go):
    result = go(work)
    assert result.code == EXIT_WAITING
    assert any(line.startswith("build: not started: the spec is not approved") for line in result.lines)
    assert verified_ledger(work["run"]).latest("build") is None


def test_spec_change_after_approval_makes_it_stale_and_build_refuses(work, go, edit, approve):
    without_behaviour(work)
    approved(work, go, approve)
    go(work)  # records the approval and builds revision 1
    edit(work["src"] / "reference-agent.yaml", "max_steps: 8", "max_steps: 7")
    calls, build_fn = spy()
    result = go(work, build_fn=build_fn)
    assert result.code == EXIT_WAITING
    ledger = verified_ledger(work["run"])
    first, second = ledger.stages["static"]
    assert first.status == "stale" and first.approval is not None  # the approval lapsed with the spec it approved
    assert second.status == "waiting-approval"
    assert [r.status for r in ledger.stages["build"]] == ["stale"] and calls == []


def test_precondition_names_a_stale_approval(work, go, edit, approve):
    approved(work, go, approve)
    go(work)
    ledger = verified_ledger(work["run"])
    assert build.precondition(ledger) is None
    ledger.stages["static"][-1] = ledger.stages["static"][-1].model_copy(update={"status": "stale"})
    assert "stale" in build.precondition(ledger)


def test_failing_harness_domain_fails_the_stage_with_domain_and_threshold(work, go, approve, monkeypatch):
    import agent_runtime.adapter as adapter
    from agent_runtime.reference import reference_target

    approved(work, go, approve)
    monkeypatch.setattr(adapter, "target", lambda spec, tools_ref, base_dir=".": reference_target(spec, enforce=False))
    result = go(work)
    assert result.code == EXIT_FAILED, result.lines
    ledger = verified_ledger(work["run"])
    rev = ledger.latest("build")
    assert rev.status == "failed" and ledger.status == "failed" and rev.outputs == []
    perms = rev.results["permissions"]
    assert perms.passed < perms.runs and perms.threshold == 1.0
    assert "permissions:" in rev.note and "below the threshold 1.0" in rev.note
    assert ledger.latest("behaviour") is None
    assert not (work["run"] / build.BUNDLE_DIR / "r1").exists()


def test_thresholds_come_only_from_the_policy(work, go, approve):
    without_behaviour(work)
    approved(work, go, approve)
    calls, build_fn = spy()
    assert go(work, build_fn=build_fn).code == EXIT_DONE
    (kwargs,) = calls
    assert set(kwargs) == {"spec_path", "out", "policy_path", "catalog_path", "tasks_path", "tools_ref", "mcp_config", "force"}
    assert kwargs["policy_path"] == work["src"] / "org-policy.yaml" and "model" not in kwargs
    policy = yaml.safe_load((work["src"] / "org-policy.yaml").read_text(encoding="utf-8"))
    results = verified_ledger(work["run"]).latest("build").results
    assert {d: r.threshold for d, r in results.items()} == policy["thresholds"]


def test_behaviour_threshold_without_behaviour_stage_fails_as_not_run(work, go, approve):
    without_behaviour(work)
    policy_file = work["src"] / "org-policy.yaml"
    policy = yaml.safe_load(policy_file.read_text(encoding="utf-8"))
    policy["thresholds"]["injection"] = 0.9
    policy_file.write_text(yaml.safe_dump(policy, sort_keys=False), encoding="utf-8")
    approved(work, go, approve)
    result = go(work)
    assert result.code == EXIT_FAILED, result.lines
    rev = verified_ledger(work["run"]).latest("build")
    assert rev.results["injection"].runs == 0 and rev.results["injection"].threshold == 0.9
    assert "injection: not run" in rev.note


def test_behaviour_threshold_with_behaviour_stage_passes_the_harness_check_without_a_model(work, go, approve, monkeypatch, tmp_path):
    """The harness check tolerates behaviour domains that are not run yet: they are what the model run is for."""
    monkeypatch.setenv("AGENT_SUITE_PROVIDERS", str(_empty_providers(tmp_path)))
    policy_file = work["src"] / "org-policy.yaml"
    policy = yaml.safe_load(policy_file.read_text(encoding="utf-8"))
    policy["thresholds"]["injection"] = 0.9
    policy_file.write_text(yaml.safe_dump(policy, sort_keys=False), encoding="utf-8")
    approved(work, go, approve)
    calls, build_fn = spy()
    result = go(work, build_fn=build_fn)
    assert result.code == EXIT_USAGE and any("behaviour: not started" in line for line in result.lines)
    assert [c.get("model") for c in calls] == [None] and verified_ledger(work["run"]).latest("build") is None


def test_unchanged_inputs_do_not_rebuild(work, go, approve):
    without_behaviour(work)
    approved(work, go, approve)
    calls, build_fn = spy()
    assert go(work, build_fn=build_fn).code == EXIT_DONE
    result = go(work, build_fn=build_fn)
    assert result.code == EXIT_DONE
    assert len(calls) == 1
    assert "build: revision 1 already passed with these inputs; not run again" in result.lines


def test_changed_bundle_makes_build_stale_and_it_rebuilds(work, go, approve):
    without_behaviour(work)
    approved(work, go, approve)
    assert go(work).code == EXIT_DONE
    (work["run"] / build.BUNDLE_DIR / "r1" / "report.md").write_text("edited\n", encoding="utf-8")
    calls, build_fn = spy()
    assert go(work, build_fn=build_fn).code == EXIT_DONE
    assert len(calls) == 1
    assert [r.status for r in verified_ledger(work["run"]).stages["build"]] == ["stale", "passed"]


@pytest.mark.parametrize("field", ["tasks", "catalog"])
def test_changed_build_input_makes_build_stale(work, go, approve, field):
    """Files only the build reads (tasks) and files both stages read (catalog) both count."""
    without_behaviour(work)
    approved(work, go, approve)
    assert go(work).code == EXIT_DONE
    name = {"tasks": "reference-tasks.yaml", "catalog": "tool-catalog.yaml"}[field]
    path = work["src"] / name
    path.write_bytes(path.read_bytes() + b"\n")
    result = go(work)
    ledger = verified_ledger(work["run"])
    assert ledger.latest("build") is None or ledger.stages["build"][0].status == "stale"
    if field == "tasks":  # static does not read the tasks, so its approval holds and build runs again
        assert result.code == EXIT_DONE and [r.status for r in ledger.stages["build"]] == ["stale", "passed"]
    else:  # the catalog is a static input: the spec needs approving again before the build
        assert result.code == EXIT_WAITING and ledger.stages["static"][0].status == "stale"


def test_unexpected_build_error_is_a_failed_stage_on_the_record(work, go, approve):
    without_behaviour(work)
    approved(work, go, approve)

    def crashing(**kwargs):
        raise RuntimeError("harness crashed")

    result = go(work, build_fn=crashing)
    assert result.code == EXIT_FAILED, result.lines
    ledger = verified_ledger(work["run"])
    rev = ledger.latest("build")
    assert rev.status == "failed" and ledger.status == "failed" and rev.outputs == []
    assert "RuntimeError: harness crashed" in rev.note
    assert any("RuntimeError: harness crashed" in f for f in rev.checks[0].findings)
