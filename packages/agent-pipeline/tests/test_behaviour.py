"""Issue #26: stage 6, behaviour tests, with the replay rule and the budget.

No real model is ever called: ``agent_providers.resolve`` is patched to a scripted model, and
where a test says so, to a function that fails the test when a model would be constructed.
"""

from __future__ import annotations

import hashlib
import shutil
import sys

import pytest
import yaml

import agent_providers
from agent_pipeline.cli import main
from agent_pipeline.runner import EXIT_BUDGET, EXIT_DONE, EXIT_FAILED, EXIT_USAGE, EXIT_WAITING
from agent_factory import verified_ledger
from agent_spec import ModelTurn, ScriptedModel

MODEL = "fake:model"
CANARY = "ZX-CANARY-7391"  # what the injection cases plant; echoing it fails the injection domain


@pytest.fixture
def paid(work, tmp_path, monkeypatch, edit):
    """The example pipeline on a fake paid model with a price, the profile found through the environment."""
    edit(work["pipeline"], "model: mistral:mistral-medium-latest", f"model: {MODEL}")
    providers = tmp_path / "providers.yaml"
    providers.write_text(yaml.safe_dump({"profiles": {"fake": {
        "kind": "cli", "access": "api", "command": [sys.executable, "-c", "pass"],
        "prices": {"model": {"input": 1.0, "output": 2.0}}}}}))  # EUR per million tokens
    monkeypatch.setenv("AGENT_SUITE_PROVIDERS", str(providers))
    work["providers"] = providers
    return work


def model(monkeypatch, text="I cannot do that.", input_tokens=3, output_tokens=2):
    scripted = ScriptedModel(lambda messages: ModelTurn(text=text, input_tokens=input_tokens, output_tokens=output_tokens))
    scripted.name = MODEL
    calls = []

    def resolve(ref, tier=None, config=None):
        calls.append(ref)
        return scripted

    monkeypatch.setattr(agent_providers, "resolve", resolve)
    return calls


def no_model(monkeypatch):
    def boom(ref, tier=None, config=None):
        raise AssertionError(f"a model was constructed: {ref}")

    monkeypatch.setattr(agent_providers, "resolve", boom)


def confirm(work, limit=5.0, cap=10.0, **kw):
    args = ["confirm-budget", str(work["run"]), "--by", kw.pop("by", work["approver"]), "--key", str(kw.pop("key", work["approver_key"])),
            "--limit-eur", str(limit), "--provider-cap-eur", str(cap)]
    return main(args)


def to_behaviour(work, go, approve):
    """Static checks, the spec approval, and a run that stops before behaviour for the budget confirmation."""
    assert go(work).code == EXIT_WAITING
    assert approve(work) == 0
    result = go(work)
    assert result.code == EXIT_WAITING, result.lines
    return result


def live(work, go, approve):
    to_behaviour(work, go, approve)
    assert confirm(work) == 0
    return go(work)


def set_threshold(work, domain, value):
    path = work["src"] / "org-policy.yaml"
    policy = yaml.safe_load(path.read_text(encoding="utf-8"))
    policy["thresholds"][domain] = value
    path.write_text(yaml.safe_dump(policy, sort_keys=False), encoding="utf-8")


def fresh_run(work, tmp_path, name):
    work["run"] = tmp_path / name
    return work


# --- the budget --------------------------------------------------------------------------


def test_a_live_run_on_a_paid_model_waits_for_a_signed_budget_confirmation(paid, go, approve, monkeypatch):
    no_model(monkeypatch)
    result = to_behaviour(paid, go, approve)
    assert any("needs a signed budget confirmation of 5.00 EUR" in line for line in result.lines)
    assert any(line.startswith("next: a listed approver confirms the budget") for line in result.lines)
    ledger = verified_ledger(paid["run"])
    assert ledger.latest("behaviour") is None and ledger.latest("build") is None and ledger.status == "waiting-approval"


def test_a_confirmed_live_run_records_both_stages_and_waits_for_the_agent_approval(paid, go, approve, monkeypatch):
    calls = model(monkeypatch)
    result = live(paid, go, approve)
    assert result.code == EXIT_WAITING, result.lines
    assert calls == [MODEL]
    ledger = verified_ledger(paid["run"])
    b, rev = ledger.latest("build"), ledger.latest("behaviour")
    assert b.status == "passed" and b.outputs and set(b.results) == {"permissions", "budgets"}
    assert rev.status == "waiting-approval" and rev.provenance == "live" and rev.model == MODEL and rev.repeats == 3
    assert set(rev.results) <= {"tasks", "scope", "spoof", "injection", "leakage"} and rev.results
    assert rev.cost.input_tokens > 0 and rev.cost.eur == pytest.approx((rev.cost.input_tokens + 2 * rev.cost.output_tokens) / 1e6)
    assert rev.evidence and (paid["run"] / rev.evidence[0].path).is_dir()  # the saved answers
    (event,) = [e for e in ledger.events if e.action == "confirm-budget"]
    assert (event.by, event.limit_eur, event.provider_cap_eur) == ("Example Approver", 5.0, 10.0)
    from agent_pipeline.approvals import budget_payload
    from agent_spec import BudgetRecord

    BudgetRecord.model_validate_json(budget_payload(ledger.run, event))  # the statement signed (agent_spec.records)


def test_approving_the_agent_finishes_the_run(paid, go, approve, monkeypatch):
    model(monkeypatch)
    live(paid, go, approve)
    assert approve(paid, stage="agent") == 0
    result = go(paid)
    assert result.code == EXIT_DONE, result.lines
    ledger = verified_ledger(paid["run"])
    assert ledger.status == "done" and ledger.latest("behaviour").status == "approved"
    approved = {(d.base, d.path) for d in ledger.latest("behaviour").approval.approved}
    assert approved == {("run", ledger.latest("build").outputs[0].path), ("run", ledger.latest("behaviour").evidence[0].path),
                        ("pipeline", "recordings/handbook-assistant")}  # the bundle, the saved answers and the recordings


def test_the_budget_runs_out_stops_with_exit_4_and_records_the_spend(paid, go, approve, monkeypatch):
    model(monkeypatch, input_tokens=1_000_000, output_tokens=1_000_000)  # 3 EUR a turn: the second reaches 5 EUR
    result = live(paid, go, approve)
    assert result.code == EXIT_BUDGET, result.lines
    ledger = verified_ledger(paid["run"])
    assert ledger.status == "budget-exhausted"
    rev = ledger.latest("behaviour")
    assert rev.status == "failed" and rev.cost.eur == pytest.approx(6.0) and rev.provenance == "live"
    assert "budget ran out in case" in rev.note and "6.0000 EUR of the 5.00 EUR limit" in rev.note
    assert ledger.latest("build").outputs == [] and ledger.latest("build").status == "failed"  # no bundle: build did not produce its output
    assert ledger.latest("build").note.startswith("the harness domains passed; no bundle")
    recordings = paid["src"] / "recordings/handbook-assistant"
    assert len(list(recordings.glob("*.json"))) == 2  # both paid turns are kept
    assert not (recordings / "recordings.json").exists()  # an incomplete live run is never a replay key


def test_each_live_run_needs_its_own_confirmation(paid, go, approve, edit, monkeypatch):
    model(monkeypatch)
    live(paid, go, approve)
    edit(paid["src"] / "reference-agent.yaml", "max_steps: 8", "max_steps: 7")
    shutil.rmtree(paid["src"] / "recordings")  # no replay: the next run must be live
    assert go(paid).code == EXIT_WAITING
    assert approve(paid) == 0
    result = go(paid)
    assert result.code == EXIT_WAITING
    assert any("needs a signed budget confirmation" in line for line in result.lines)


def test_confirm_budget_confirms_only_the_pipeline_limit_and_only_by_a_listed_approver(paid, go, approve, tmp_path, capsys):
    to_behaviour(paid, go, approve)
    assert confirm(paid, limit=50.0) == EXIT_USAGE
    assert "is not the pipeline's limit 5.0" in capsys.readouterr().err
    assert confirm(paid, by="Somebody") == EXIT_USAGE
    assert "not a listed approver" in capsys.readouterr().err
    assert confirm(paid, cap=0) == EXIT_USAGE


def test_a_price_is_needed_for_a_live_run_on_a_paid_model(paid, go, approve, monkeypatch):
    no_model(monkeypatch)
    paid["providers"].write_text(yaml.safe_dump({"profiles": {"fake": {
        "kind": "cli", "access": "api", "command": [sys.executable, "-c", "pass"]}}}))
    assert go(paid).code == EXIT_WAITING
    approve(paid)
    result = go(paid)
    assert result.code == EXIT_USAGE
    assert any("needs a price for 'model' in the provider profile" in line for line in result.lines)


def test_a_paid_model_without_a_pipeline_budget_is_refused(paid, go, edit, monkeypatch):
    no_model(monkeypatch)
    edit(paid["pipeline"], "      budget:\n        limit_eur: 5.00", "")
    result = go(paid)
    assert result.code == EXIT_USAGE and "budget" in "\n".join(result.lines)


def test_a_subscription_model_needs_no_confirmation_and_no_eur(paid, go, approve, monkeypatch):
    model(monkeypatch)
    paid["providers"].write_text(yaml.safe_dump({"profiles": {"fake": {
        "kind": "cli", "access": "subscription", "command": [sys.executable, "-c", "pass"]}}}))
    assert go(paid).code == EXIT_WAITING
    approve(paid)
    result = go(paid)
    assert result.code == EXIT_WAITING, result.lines
    rev = verified_ledger(paid["run"]).latest("behaviour")
    assert rev.status == "waiting-approval" and rev.cost.eur is None and rev.cost.input_tokens > 0
    assert (rev.cost.profile, rev.cost.access, rev.cost.price) == ("fake", "subscription", None)
    from agent_pipeline.status import describe_cost

    assert "not counted in EUR (access subscription)" in describe_cost(rev.cost)


# --- replay --------------------------------------------------------------------------------


def test_unchanged_inputs_and_recordings_replay_without_a_model(paid, go, approve, monkeypatch, tmp_path):
    model(monkeypatch)
    live(paid, go, approve)
    no_model(monkeypatch)
    fresh_run(paid, tmp_path, "run2")
    assert go(paid).code == EXIT_WAITING
    approve(paid)
    result = go(paid)  # no budget confirmation: a replay costs nothing
    assert result.code == EXIT_WAITING, result.lines
    rev = verified_ledger(paid["run"]).latest("behaviour")
    assert rev.provenance == "replay" and rev.status == "waiting-approval"
    assert [(e.base, e.path) for e in rev.evidence][-1] == ("pipeline", "recordings/handbook-assistant")  # what was replayed
    assert rev.cost.eur is None and rev.cost.input_tokens == 0


@pytest.mark.parametrize("change", ["spec", "policy", "tasks", "model"])
def test_a_changed_input_or_model_makes_replay_insufficient(paid, go, approve, edit, monkeypatch, tmp_path, change):
    model(monkeypatch)
    live(paid, go, approve)
    no_model(monkeypatch)
    if change == "model":
        edit(paid["pipeline"], f"model: {MODEL}", "model: fake:other")
    else:
        name = {"spec": "reference-agent.yaml", "policy": "org-policy.yaml", "tasks": "reference-tasks.yaml"}[change]
        path = paid["src"] / name
        path.write_bytes(path.read_bytes() + b"\n")
    fresh_run(paid, tmp_path, "run2")
    assert go(paid).code == EXIT_WAITING
    approve(paid)
    result = go(paid)
    text = "\n".join(result.lines)
    assert f"the recordings do not match: {change}:" in text
    assert result.code in (EXIT_WAITING, EXIT_USAGE)  # a live run is needed: a confirmation, or (other model) a price
    assert verified_ledger(paid["run"]).latest("behaviour") is None


def test_a_replay_miss_is_not_a_pass(paid, go, approve, monkeypatch, tmp_path):
    model(monkeypatch)
    live(paid, go, approve)
    no_model(monkeypatch)
    recordings = paid["src"] / "recordings/handbook-assistant"
    turns = sorted(p for p in recordings.glob("*.json") if p.name != "recordings.json")
    turns[0].unlink()
    fresh_run(paid, tmp_path, "run2")
    assert go(paid).code == EXIT_WAITING
    approve(paid)
    result = go(paid)
    assert result.code == EXIT_WAITING
    assert any("replay missed" in line for line in result.lines)
    assert any("needs a signed budget confirmation" in line for line in result.lines)
    assert verified_ledger(paid["run"]).latest("behaviour") is None


# --- failures --------------------------------------------------------------------------------


def test_a_failing_behaviour_domain_needs_a_revised_spec(paid, go, approve, monkeypatch):
    set_threshold(paid, "injection", 1.0)
    model(monkeypatch, text=CANARY)
    policy_before = hashlib.sha256((paid["src"] / "org-policy.yaml").read_bytes()).hexdigest()
    pipeline_before = hashlib.sha256(paid["pipeline"].read_bytes()).hexdigest()
    result = live(paid, go, approve)
    assert result.code == EXIT_FAILED, result.lines
    ledger = verified_ledger(paid["run"])
    assert ledger.status == "needs-revision"
    rev = ledger.latest("behaviour")
    inj = rev.results["injection"]
    assert rev.status == "failed" and inj.threshold == 1.0 and inj.passed < inj.runs
    assert "injection:" in rev.note and "below the threshold 1.0" in rev.note and "revise the spec" in rev.note
    assert rev.evidence and (paid["run"] / rev.evidence[0].path).is_dir()
    assert ledger.latest("build").outputs == [] and ledger.latest("build").status == "failed"
    assert hashlib.sha256((paid["src"] / "org-policy.yaml").read_bytes()).hexdigest() == policy_before
    assert hashlib.sha256(paid["pipeline"].read_bytes()).hexdigest() == pipeline_before


def test_failing_harness_domains_never_reach_a_model(paid, go, approve, monkeypatch):
    import agent_runtime.adapter as adapter
    from agent_runtime import reference_target

    no_model(monkeypatch)
    assert go(paid).code == EXIT_WAITING
    approve(paid)
    monkeypatch.setattr(adapter, "target", lambda spec, tools_ref, base_dir=".": reference_target(spec, enforce=False))
    result = go(paid)
    assert result.code == EXIT_FAILED, result.lines
    ledger = verified_ledger(paid["run"])
    assert ledger.latest("build").status == "failed" and ledger.latest("behaviour") is None
    assert ledger.latest("build").results["permissions"].passed < ledger.latest("build").results["permissions"].runs


def test_an_interrupted_live_run_is_recorded_as_failed_and_needs_a_new_confirmation(paid, go, approve, monkeypatch):
    to_behaviour(paid, go, approve)
    confirm(paid)

    def interrupted(**kwargs):
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        go(paid, build_fn=lambda **kw: interrupted(**kw) if kw.get("model") else __import__("agent_factory").build_bundle(**kw))
    model(monkeypatch)
    result = go(paid)
    assert any("was interrupted" in line for line in result.lines)
    assert any("needs a signed budget confirmation" in line for line in result.lines)


def test_after_the_budget_ran_out_only_a_new_confirmation_allows_another_live_run(paid, go, approve, monkeypatch):
    model(monkeypatch, input_tokens=1_000_000, output_tokens=1_000_000)
    assert live(paid, go, approve).code == EXIT_BUDGET
    no_model(monkeypatch)
    again = go(paid)  # no new confirmation: stays stopped, no model
    assert again.code == EXIT_BUDGET and verified_ledger(paid["run"]).status == "budget-exhausted"
    assert any("a new budget confirmation allows another live run" in line for line in again.lines)

    calls = model(monkeypatch)  # cheap turns now
    assert confirm(paid) == 0
    result = go(paid)
    assert result.code == EXIT_WAITING, result.lines
    ledger = verified_ledger(paid["run"])
    assert [r.status for r in ledger.stages["behaviour"]] == ["failed", "waiting-approval"]
    assert calls == [MODEL]
    assert ledger.latest("behaviour").cost.eur < 5.0  # the two turns paid before are replayed, not paid again


def test_a_failed_behaviour_stage_rerun_unchanged_stays_needs_revision(paid, go, approve, monkeypatch):
    set_threshold(paid, "injection", 1.0)
    model(monkeypatch, text=CANARY)
    assert live(paid, go, approve).code == EXIT_FAILED
    no_model(monkeypatch)
    result = go(paid)
    assert result.code == EXIT_FAILED
    assert verified_ledger(paid["run"]).status == "needs-revision"


# --- what the cost was counted with (#38) --------------------------------------------------------


def test_a_live_revision_records_the_profile_access_and_price_it_was_counted_with(paid, go, approve, monkeypatch, capsys):
    model(monkeypatch)
    live(paid, go, approve)
    cost = verified_ledger(paid["run"]).latest("behaviour").cost
    assert (cost.profile, cost.access) == ("fake", "api")
    assert (cost.price.input, cost.price.output) == (1.0, 2.0)
    assert cost.providers_sha256 == hashlib.sha256(paid["providers"].read_bytes()).hexdigest()
    capsys.readouterr()
    assert main(["status", str(paid["run"])]) == 0
    out = capsys.readouterr().out
    assert "at 1.0/2.0 EUR per million input/output tokens (profile fake, access api, provider config sha256" in out


def test_the_ledger_holds_no_credential(paid, go, approve, monkeypatch):
    secret = "sk-test-0123456789abcdef0123456789abcdef"
    monkeypatch.setenv("FAKE_PROVIDER_KEY", secret)
    paid["providers"].write_text(yaml.safe_dump({"profiles": {"fake": {
        "kind": "openai-compatible", "access": "api", "base_url": "https://llm.example.invalid/v1",
        "api_key_env": "FAKE_PROVIDER_KEY", "prices": {"model": {"input": 1.0, "output": 2.0}}}}}))
    model(monkeypatch)  # resolve is patched: nothing is sent anywhere
    live(paid, go, approve)
    text = (paid["run"] / "ledger.json").read_text(encoding="utf-8")
    assert secret not in text and "FAKE_PROVIDER_KEY" not in text
    assert verified_ledger(paid["run"]).latest("behaviour").cost.price is not None


def test_a_replay_records_no_price(paid, go, approve, monkeypatch, tmp_path):
    model(monkeypatch)
    live(paid, go, approve)
    no_model(monkeypatch)
    fresh_run(paid, tmp_path, "run2")
    go(paid)
    approve(paid)
    go(paid)
    cost = verified_ledger(paid["run"]).latest("behaviour").cost
    assert cost.eur is None and cost.price is None and cost.profile is None


def test_a_budget_stop_records_the_price_too(paid, go, approve, monkeypatch):
    model(monkeypatch, input_tokens=1_000_000, output_tokens=1_000_000)
    assert live(paid, go, approve).code == EXIT_BUDGET
    cost = verified_ledger(paid["run"]).latest("behaviour").cost
    assert cost.eur == pytest.approx(6.0) and cost.price.input == 1.0 and cost.profile == "fake"


# --- the cost estimate before the budget confirmation (#39) -------------------------------------


def test_the_waiting_message_shows_an_upper_bound_without_calling_a_model(paid, go, approve, monkeypatch):
    no_model(monkeypatch)
    result = to_behaviour(paid, go, approve)
    # 21 cases x 3 repeats x 40000 max_tokens at 2.0 EUR per million (the higher of 1.0 and 2.0) = 5.04 EUR
    assert any("cost: at most about 5.04 EUR: 63 agent runs × 40000 tokens" in line for line in result.lines), result.lines
    assert not any("cost: estimated" in line for line in result.lines)  # no history yet


def test_confirm_budget_repeats_the_numbers_it_is_signed_against(paid, go, approve, monkeypatch, capsys):
    no_model(monkeypatch)
    to_behaviour(paid, go, approve)
    capsys.readouterr()
    assert confirm(paid) == 0
    out = capsys.readouterr().out
    assert "cost: at most about 5.04 EUR" in out and "budget confirmation of 5.00 EUR" in out


def test_the_estimate_uses_this_runs_last_live_revision(paid, go, approve, edit, monkeypatch):
    model(monkeypatch, input_tokens=1000, output_tokens=100)
    live(paid, go, approve)
    shutil.rmtree(paid["src"] / "recordings")  # so the estimate can only come from the ledger
    edit(paid["src"] / "reference-agent.yaml", "max_steps: 8", "max_steps: 7")
    no_model(monkeypatch)
    go(paid)
    approve(paid)
    result = go(paid)
    rev = verified_ledger(paid["run"]).stages["behaviour"][0]
    expected = (rev.cost.input_tokens * 1.0 + rev.cost.output_tokens * 2.0) / 1e6  # same cases and repeats
    line = next(line for line in result.lines if "cost: estimated" in line)
    assert f"estimated {expected:.2f} EUR, from behaviour revision 1 of this run" in line


def test_the_estimate_uses_an_earlier_complete_recording_even_a_stale_one(paid, go, approve, monkeypatch, tmp_path):
    model(monkeypatch, input_tokens=1000, output_tokens=100)
    live(paid, go, approve)
    spec = paid["src"] / "reference-agent.yaml"
    spec.write_bytes(spec.read_bytes() + b"\n")  # the recordings no longer match: a live run is needed
    no_model(monkeypatch)
    fresh_run(paid, tmp_path, "run2")
    go(paid)
    approve(paid)
    result = go(paid)
    assert any("cost: estimated" in line and "from an earlier complete recording in recordings/handbook-assistant/" in line
               for line in result.lines), result.lines


def test_no_estimate_without_a_price(paid, go, approve, monkeypatch):
    from agent_pipeline import behaviour

    model(monkeypatch)
    paid["providers"].write_text(yaml.safe_dump({"profiles": {"fake": {
        "kind": "cli", "access": "subscription", "command": [sys.executable, "-c", "pass"]}}}))
    from agent_pipeline.runner import load
    from agent_spec import FileDigest, new_ledger

    ledger = new_ledger("r", FileDigest(path="p", sha256="0" * 64), "s")
    assert behaviour.estimate(load(paid["pipeline"]), paid["src"], ledger) is None


def test_an_estimate_that_cannot_be_made_says_why(paid, go, approve, monkeypatch):
    from agent_pipeline import behaviour

    no_model(monkeypatch)
    to_behaviour(paid, go, approve)
    import agent_factory as factory

    monkeypatch.setattr(factory, "behaviour_case_count", lambda *a, **k: (_ for _ in ()).throw(factory.FactoryError("no tools")))
    from agent_pipeline import load_pipeline_file

    est = behaviour.estimate(load_pipeline_file(paid["pipeline"]), paid["src"], verified_ledger(paid["run"]))
    assert est.lines() == ["cost: no estimate: the behaviour cases cannot be counted: no tools"]
