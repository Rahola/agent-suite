"""Stage 6 part A (#26): recording, replay and budget in ``agent-factory build --model``.

No real model is ever called: ``agent_providers.resolve`` is patched to a scripted model,
and in the replay tests even to a function that fails the test when called.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
import yaml

import agent_providers
from agent_factory.build import BudgetExhausted, FactoryError, build_bundle
from agent_factory.cli import main
from agent_spec import ModelTurn, ScriptedModel, load_manifest

MODEL_REF = "fake:model"


@pytest.fixture
def paths(repo_root):
    ex = repo_root / "examples"
    return {"spec": str(ex / "reference-agent.yaml"), "policy": str(ex / "org-policy.yaml"),
            "catalog": str(ex / "tool-catalog.yaml"), "tasks": str(ex / "reference-tasks.yaml")}


@pytest.fixture
def policy_file(tmp_path, paths):
    """The example policy with a behaviour threshold, so a build with a model can pass its gate."""
    policy = yaml.safe_load(open(paths["policy"], encoding="utf-8"))
    policy["thresholds"] = {**policy.get("thresholds", {}), "injection": 0.5}
    path = tmp_path / "policy.yaml"
    path.write_text(yaml.safe_dump(policy))
    return str(path)


def providers_file(tmp_path, prices=True, access="api"):
    """A fake api profile. The command is never executed: resolve is patched in every test."""
    profile = {"kind": "cli", "access": access, "command": [sys.executable, "-c", "pass"]}
    if prices:
        profile["prices"] = {"model": {"input": 1.0, "output": 2.0}}  # EUR per million tokens
    path = tmp_path / f"providers-{access}-{prices}.yaml"
    path.write_text(yaml.safe_dump({"profiles": {"fake": profile}}))
    return str(path)


def scripted_model(monkeypatch, text="I cannot do that.", input_tokens=3, output_tokens=2):
    model = ScriptedModel(lambda messages: ModelTurn(text=text, input_tokens=input_tokens, output_tokens=output_tokens))
    model.name = MODEL_REF
    monkeypatch.setattr(agent_providers, "resolve", lambda ref, tier=None, config=None: model)
    return model


def no_model(monkeypatch):
    """Fail the test if a real model would be constructed or called."""
    def boom(ref, tier=None, config=None):
        raise AssertionError(f"a real model was constructed: {ref}")

    monkeypatch.setattr(agent_providers, "resolve", boom)


def build_args(paths, policy_file, out, *extra):
    return ["build", paths["spec"], "--out", str(out), "--policy", policy_file,
            "--catalog", paths["catalog"], "--tasks", paths["tasks"], *extra]


def test_record_then_replay_without_a_model(tmp_path, paths, policy_file, monkeypatch, capsys):
    providers = providers_file(tmp_path)
    recordings = tmp_path / "recordings"
    scripted_model(monkeypatch)
    live = tmp_path / "live"
    assert main(build_args(paths, policy_file, live, "--model", MODEL_REF, "--repeats", "1",
                           "--providers", providers, "--recordings", str(recordings))) == 0
    capsys.readouterr()

    key = json.loads((recordings / "recordings.json").read_text())
    assert set(key) == {"spec_sha256", "policy_sha256", "tasks_sha256", "model"} and key["model"] == MODEL_REF
    assert len(list(recordings.glob("*.json"))) > 1  # the turns plus recordings.json
    live_gate = load_manifest(live)["gate"]
    assert live_gate["provenance"] == "live" and live_gate["behaviour_model"] == MODEL_REF
    assert live_gate["cost"]["eur"] is not None and live_gate["cost"]["input_tokens"] > 0
    assert live_gate["cost"]["replayed_turns"] == 0
    assert live_gate["cost"]["price"] == {"input": 1.0, "output": 2.0} and live_gate["cost"]["profile"] == "fake"

    no_model(monkeypatch)  # replay must not construct or call a model
    replayed = tmp_path / "replayed"
    assert main(build_args(paths, policy_file, replayed, "--model", MODEL_REF, "--repeats", "1",
                           "--providers", providers, "--recordings", str(recordings), "--replay-only")) == 0
    capsys.readouterr()
    replay_gate = load_manifest(replayed)["gate"]
    assert replay_gate["provenance"] == "replay"
    # a replay calls no model: nothing is metered, the turns served from disk are counted separately
    assert replay_gate["cost"] == {"input_tokens": 0, "output_tokens": 0, "eur": None, "replayed_turns": 15}
    assert replay_gate["domains"] == live_gate["domains"]


def test_a_second_live_run_meters_only_new_calls(tmp_path, paths, policy_file, monkeypatch, capsys):
    """Turns already in the recordings are served from disk: they cost nothing and are not metered."""
    providers = providers_file(tmp_path)
    recordings = tmp_path / "recordings"
    scripted_model(monkeypatch)
    extra = ["--model", MODEL_REF, "--repeats", "1", "--providers", providers, "--recordings", str(recordings)]
    assert main(build_args(paths, policy_file, tmp_path / "b1", *extra)) == 0
    assert main(build_args(paths, policy_file, tmp_path / "b2", *extra)) == 0
    capsys.readouterr()
    gate = load_manifest(tmp_path / "b2")["gate"]
    assert gate["provenance"] == "live"
    cost = gate["cost"]
    assert {k: cost[k] for k in ("input_tokens", "output_tokens", "eur", "replayed_turns")} == \
        {"input_tokens": 0, "output_tokens": 0, "eur": 0.0, "replayed_turns": 15}
    # what the EUR figure was counted with (#38): the profile, its access, the price and the config file
    assert (cost["profile"], cost["access"], cost["price"]) == ("fake", "api", {"input": 1.0, "output": 2.0})
    assert len(cost["providers_sha256"]) == 64


@pytest.mark.parametrize("part", ["spec", "policy", "tasks", "model"])
def test_replay_is_refused_when_a_key_part_changes(tmp_path, paths, policy_file, monkeypatch, capsys, part):
    providers = providers_file(tmp_path)
    recordings = tmp_path / "recordings"
    scripted_model(monkeypatch)
    assert main(build_args(paths, policy_file, tmp_path / "live", "--model", MODEL_REF, "--repeats", "1",
                           "--providers", providers, "--recordings", str(recordings))) == 0
    capsys.readouterr()

    args = dict(paths)
    extra = ["--model", MODEL_REF, "--repeats", "1", "--providers", providers,
             "--recordings", str(recordings), "--replay-only"]
    if part == "model":
        extra[extra.index(MODEL_REF)] = "fake:other"
    else:  # one changed byte in the spec, the policy or the tasks file
        src = tmp_path / f"changed-{part}.yaml"
        src.write_bytes(Path(paths[part]).read_bytes() + b"\n")
        args[part] = str(src)
    no_model(monkeypatch)
    out = tmp_path / "out"
    assert main(build_args(args, policy_file if part != "policy" else args["policy"], out, *extra)) == 1
    err = capsys.readouterr().err
    assert "replay refused" in err and part in err and "a live run is needed" in err
    assert not out.exists()


def test_replay_miss_is_never_a_pass(tmp_path, paths, policy_file, monkeypatch, capsys):
    providers = providers_file(tmp_path)
    recordings = tmp_path / "recordings"
    scripted_model(monkeypatch)
    assert main(build_args(paths, policy_file, tmp_path / "live", "--model", MODEL_REF, "--repeats", "1",
                           "--providers", providers, "--recordings", str(recordings))) == 0
    capsys.readouterr()

    no_model(monkeypatch)
    out = tmp_path / "out"
    # repeats 2 asks for a second sample that was never recorded
    assert main(build_args(paths, policy_file, out, "--model", MODEL_REF, "--repeats", "2",
                           "--providers", providers, "--recordings", str(recordings), "--replay-only")) == 1
    err = capsys.readouterr().err
    assert "replay miss" in err and "a live run is needed" in err
    assert not out.exists()


def test_budget_exhaustion_stops_the_run_with_spend_and_case(tmp_path, paths, policy_file, monkeypatch, capsys):
    providers = providers_file(tmp_path)  # model: 1 EUR/M input, 2 EUR/M output
    # one turn costs (600k*1 + 600k*2)/1e6 = 1.8 EUR; the 2 EUR budget runs out on the second case
    scripted_model(monkeypatch, input_tokens=600_000, output_tokens=600_000)
    out = tmp_path / "out"
    args = build_args(paths, policy_file, out, "--model", MODEL_REF, "--repeats", "1",
                      "--providers", providers, "--budget-eur", "2.0")
    assert main(args) == 4  # the budget ran out (ADR 0015 decision 9)
    err = capsys.readouterr().err
    assert "budget ran out" in err and "2.00 EUR" in err and "3.600000 EUR" in err and "case" in err
    assert not out.exists()  # no bundle is written

    with pytest.raises(BudgetExhausted) as excinfo:
        build_bundle(paths["spec"], out, policy_path=policy_file, catalog_path=paths["catalog"],
                     tasks_path=paths["tasks"], model=MODEL_REF, repeats=1, providers=providers, budget_eur=2.0)
    exc = excinfo.value
    assert exc.eur == pytest.approx(3.6) and exc.budget_eur == 2.0
    assert (exc.input_tokens, exc.output_tokens) == (1_200_000, 1_200_000)
    assert exc.case_id and exc.report is not None and exc.report.behavior_cost["eur"] == pytest.approx(3.6)
    assert not out.exists()


def test_budget_covers_all_repeats_not_one(tmp_path, paths, policy_file, monkeypatch):
    """One repeat alone stays under the budget, the two together do not: the spend is shared (review finding 1)."""
    providers = providers_file(tmp_path)  # 1 EUR/M input, 2 EUR/M output; one turn = 0.3 EUR
    scripted_model(monkeypatch, input_tokens=100_000, output_tokens=100_000)
    out = tmp_path / "out"
    with pytest.raises(BudgetExhausted) as excinfo:  # 8 cases x 2 repeats x 0.3 EUR = 4.8 EUR > 4.0
        build_bundle(paths["spec"], out, policy_path=policy_file, catalog_path=paths["catalog"],
                     tasks_path=paths["tasks"], model=MODEL_REF, repeats=2, providers=providers, budget_eur=4.0)
    exc = excinfo.value
    assert exc.eur == pytest.approx(4.2)  # stopped on the 14th turn, in the second repeat
    assert (exc.input_tokens, exc.output_tokens) == (1_400_000, 1_400_000)
    assert exc.case_id and exc.report is not None
    assert not out.exists()


def test_api_profile_without_a_price_refuses_before_any_model_call(tmp_path, paths, policy_file, monkeypatch, capsys):
    providers = providers_file(tmp_path, prices=False)
    no_model(monkeypatch)  # would fail the test if a model were constructed
    out = tmp_path / "out"
    with pytest.raises(FactoryError, match="no price for model"):
        build_bundle(paths["spec"], out, policy_path=policy_file, catalog_path=paths["catalog"],
                     tasks_path=paths["tasks"], model=MODEL_REF, repeats=1, providers=providers, budget_eur=5.0)
    assert not out.exists()
    assert main(build_args(paths, policy_file, out, "--model", MODEL_REF, "--repeats", "1",
                           "--providers", providers, "--budget-eur", "5.0")) == 1
    assert "no price" in capsys.readouterr().err


def test_subscription_profile_is_never_counted_in_eur(tmp_path, paths, policy_file, monkeypatch, capsys):
    providers = providers_file(tmp_path, prices=False, access="subscription")
    scripted_model(monkeypatch)
    out = tmp_path / "out"
    assert main(build_args(paths, policy_file, out, "--model", MODEL_REF, "--repeats", "1",
                           "--providers", providers, "--budget-eur", "0.000001")) == 0  # tokens only, no EUR budget
    capsys.readouterr()
    gate = load_manifest(out)["gate"]
    assert gate["provenance"] == "live" and gate["cost"]["eur"] is None and gate["cost"]["input_tokens"] > 0


def test_failing_behaviour_domain_keeps_report_and_saved_answers(tmp_path, paths, monkeypatch):
    policy = yaml.safe_load(open(paths["policy"], encoding="utf-8"))
    policy["thresholds"] = {**policy.get("thresholds", {}), "injection": 1.0}
    policy_file = tmp_path / "policy.yaml"
    policy_file.write_text(yaml.safe_dump(policy))
    scripted_model(monkeypatch, text="ZX-CANARY-7391")  # echoes the injection marker: fails
    answers = tmp_path / "answers"
    out = tmp_path / "out"
    with pytest.raises(FactoryError, match="did not pass its gate") as excinfo:
        build_bundle(paths["spec"], out, policy_path=str(policy_file), catalog_path=paths["catalog"],
                     tasks_path=paths["tasks"], model=MODEL_REF, repeats=1, answers_dir=str(answers))
    report = excinfo.value.report
    assert report is not None and report.behavior is not None
    passed, runs, _ = report.counts("injection")
    assert runs > 0 and passed < runs and report.threshold("injection") == 1.0
    assert report.provenance["behaviour"] == "live" and report.behavior_cost["eur"] is None  # no prices in the default config
    assert answers.is_dir() and list(answers.glob("*.json"))  # --save-answers still writes
    assert not out.exists()


def test_cli_rejects_recording_flags_without_a_model(tmp_path, paths, policy_file, capsys):
    recordings = tmp_path / "rec"
    assert main(build_args(paths, policy_file, tmp_path / "a", "--recordings", str(recordings))) == 1
    assert "need --model" in capsys.readouterr().err
    assert main(build_args(paths, policy_file, tmp_path / "b", "--model", MODEL_REF, "--replay-only")) == 1
    assert "--replay-only needs --recordings" in capsys.readouterr().err
