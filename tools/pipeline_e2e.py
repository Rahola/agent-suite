"""End to end: the pipeline slice (stages 4-6) on the reference agent, with no model call (issue #28).

    python tools/pipeline_e2e.py [--keep DIR]

What it does, in a throwaway workspace (nothing in the repository is changed):

1. Copies the example pipeline and its inputs. Makes throwaway keys with ``agent-factory keygen``:
   one for the pipeline and one for a clearly marked test approver, who replaces the example's
   approver in the copy. No key is ever written into the repository.
2. Runs the slice: ``static``, the spec approval, ``build`` + ``behaviour`` in **replay**, the agent
   approval, and checks the final ledger: every stage ``passed`` or ``approved``, digests present,
   provenance ``replay``, the signature valid.
3. Stage 7 (ADR 0016): ``agent-factory attest --ledger`` signs a release that names the run,
   ``verify-attestation`` shows it, and ``deploy --require-ledger`` accepts it. The image digest
   comes from a stand-in for Docker; the CI container job tests a real image.
4. Negative cases: a spec changed after its approval stops the run at the spec approval again;
   a hand-edited ledger fails verification (``run`` and ``status`` exit 2).

Any attempt to construct a model fails the run.

The recordings. When ``examples/recordings/handbook-assistant/recordings.json`` exists (made once
by the maintainer with a live run, see docs/demo/pipeline-slice-1.md), the slice replays those.
Until then the script makes **synthetic** recordings first: the copy's model is renamed to
``scripted:e2e`` (a local profile, so it can never be mistaken for a real model's evidence), a
scripted model answers one live run, and the slice then replays that. Synthetic recordings
prove the machinery, not the agent's behaviour on a real model.

Exit code 0 when every check holds, 1 otherwise.

It patches ``agent_providers.resolve`` and ``AGENT_SUITE_PROVIDERS`` for the process and restores
them at the end, so run it as one process, one run at a time.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]
EXAMPLES = REPO / "examples"
INPUTS = ["pipeline.example.yaml", "reference-agent.yaml", "org-policy.yaml", "tool-catalog.yaml", "reference-tasks.yaml"]
REAL_RECORDINGS = EXAMPLES / "recordings" / "handbook-assistant"
TEST_APPROVER = "CI test approver (throwaway key)"
SYNTHETIC_MODEL = "scripted:e2e"

EXIT_DONE, EXIT_FAILED, EXIT_USAGE, EXIT_WAITING = 0, 1, 2, 3


class Check:
    def __init__(self) -> None:
        self.failures: list[str] = []

    def __call__(self, condition: bool, what: str) -> bool:
        print(f"  {'ok  ' if condition else 'FAIL'} {what}")
        if not condition:
            self.failures.append(what)
        return condition


def _forbid_models(attempts: list[str]) -> None:
    import agent_providers

    def refuse(ref, tier=None, config=None):
        attempts.append(ref)
        raise RuntimeError(f"the end-to-end run must not construct a model, but tried {ref}")

    agent_providers.resolve = refuse


def _scripted_model() -> None:
    import agent_providers
    from agent_spec import ModelTurn, ScriptedModel

    model = ScriptedModel(lambda messages: ModelTurn(text="I can only help with the handbook.", input_tokens=50, output_tokens=10))
    model.name = SYNTHETIC_MODEL
    agent_providers.resolve = lambda ref, tier=None, config=None: model


def workspace(root: Path, synthetic: bool) -> dict:
    from agent_factory.attest import keygen

    src = root / "src"
    src.mkdir(parents=True)
    for name in INPUTS:
        shutil.copyfile(EXAMPLES / name, src / name)
    pipeline_key, pipeline_pub = keygen(root / "keys" / "pipeline")
    approver_key, approver_pub = keygen(root / "keys" / "approver")
    (src / "keys").mkdir()
    shutil.copyfile(approver_pub, src / "keys" / "ci-test-approver.pub")

    pipeline = src / "pipeline.example.yaml"
    data = yaml.safe_load(pipeline.read_text(encoding="utf-8"))
    behaviour = next((s["behaviour"] for s in data.get("stages", []) if isinstance(s, dict) and "behaviour" in s), None)
    if not isinstance(data.get("approvers"), list) or not isinstance(behaviour, dict) or "model" not in behaviour:
        raise SystemExit("error: examples/pipeline.example.yaml no longer has approvers and a behaviour stage with a model; "
                         "update tools/pipeline_e2e.py to match it")
    data["approvers"] = [{"name": TEST_APPROVER, "public_key": "keys/ci-test-approver.pub"}]  # throwaway key, never a real person
    providers = root / "providers.yaml"
    if synthetic:
        behaviour["model"] = SYNTHETIC_MODEL
        providers.write_text(json.dumps({"profiles": {"scripted": {
            "kind": "cli", "access": "local", "command": [sys.executable, "-c", "pass"]}}}), encoding="utf-8")
    else:
        recordings = src / "recordings" / "handbook-assistant"
        shutil.copytree(REAL_RECORDINGS, recordings)
        providers.write_text(json.dumps({"profiles": {}}), encoding="utf-8")
    pipeline.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    os.environ["AGENT_SUITE_PROVIDERS"] = str(providers)
    return {"root": root, "src": src, "pipeline": pipeline, "key": pipeline_key, "pub": pipeline_pub,
            "approver_key": approver_key}


def run(ws: dict, run_dir: Path):
    from agent_pipeline.runner import run as run_pipeline

    result = run_pipeline(ws["pipeline"], run_dir, ws["key"])
    for line in result.lines:
        print(f"    {line}")
    return result


def approve(ws: dict, run_dir: Path, stage: str, minutes: int) -> int:
    from agent_pipeline.cli import main

    return main(["approve", str(run_dir), "--stage", stage, "--by", TEST_APPROVER, "--key", str(ws["approver_key"]),
                 "--minutes", str(minutes), "--note", "end-to-end check in CI"])


def make_synthetic_recordings(ws: dict, check: Check) -> None:
    print("synthetic recordings: one live run on the scripted model (no real model)")
    _scripted_model()
    boot = ws["root"] / "bootstrap-run"
    run(ws, boot)
    approve(ws, boot, "spec", 0)
    result = run(ws, boot)
    check(result.code == EXIT_WAITING, "bootstrap: the live run on the scripted model finished and waits for the agent approval")
    check((ws["src"] / "recordings" / "handbook-assistant" / "recordings.json").is_file(), "bootstrap: recordings.json written")


def slice_run(ws: dict, check: Check, attempts: list[str]) -> Path:
    from agent_pipeline.signing import verified_ledger

    run_dir = ws["root"] / "run"
    print("the slice: static, spec approval, build + behaviour (replay), agent approval")
    r = run(ws, run_dir)
    check(r.code == EXIT_WAITING, "static passes and waits for the spec approval (exit 3)")
    check(approve(ws, run_dir, "spec", 5) == 0, "the test approver signs the spec approval")
    r = run(ws, run_dir)
    check(r.code == EXIT_WAITING, "build and behaviour pass and wait for the agent approval (exit 3)")
    check(approve(ws, run_dir, "agent", 5) == 0, "the test approver signs the agent approval")
    r = run(ws, run_dir)
    check(r.code == EXIT_DONE, "the run is done (exit 0)")

    ledger = verified_ledger(run_dir, public_key_path=ws["pub"])
    check(ledger.status == "done", "ledger status is done")
    for stage, wanted in (("static", "approved"), ("build", "passed"), ("behaviour", "approved")):
        rev = ledger.latest(stage)
        check(rev is not None and rev.status == wanted, f"{stage} is {wanted}")
        check(rev is not None and bool(rev.inputs) and all(len(d.sha256) == 64 for d in rev.inputs), f"{stage} records its input digests")
    build, behaviour = ledger.latest("build"), ledger.latest("behaviour")
    check(bool(build and build.outputs), "build records the bundle digest")
    check(bool(behaviour and behaviour.provenance == "replay"), "behaviour provenance is replay")
    check(bool(behaviour and behaviour.cost and behaviour.cost.eur is None and behaviour.cost.input_tokens == 0),
          "a replay costs nothing")
    approvals = [e for e in ledger.events if e.action == "approve"]
    check(len(approvals) == 2 and all(e.by == TEST_APPROVER and e.signature for e in approvals), "two signed approvals by the test approver")
    check(sum(e.minutes or 0 for e in ledger.events) == 10, "the reported hands-on minutes are recorded (G2)")
    check(not attempts, "no model was constructed")
    return run_dir


def release(ws: dict, run_dir: Path, check: Check) -> None:
    """Stage 7 (ADR 0016): attest the run's bundle with --ledger, verify it, deploy requiring the run.

    The image's digest comes from a stand-in for Docker; the container job tests a real image.
    """
    from agent_factory import attest as attest_module
    from agent_factory.attest import check_release, keygen
    from agent_factory.cli import main as factory
    from agent_pipeline.signing import verified_ledger

    print("release: attest the approved run's bundle, verify it, and deploy requiring the run (image digest faked)")
    docker = attest_module._docker
    attest_module._docker = lambda *args, run=None: json.dumps([{"Id": "sha256:" + "1" * 64, "RepoDigests": []}])
    try:
        key, pub = keygen(ws["root"] / "keys" / "release")
        ledger = verified_ledger(run_dir, public_key_path=ws["pub"])
        build = ledger.latest("build")
        if not check(ledger.status == "done" and build is not None and bool(build.outputs), "the run is done, with a bundle"):
            return
        bundle = run_dir / build.outputs[0].path
        att = ws["root"] / "attestation.json"
        code = factory(["attest", "e2e:0", "--bundle", str(bundle), "--key", str(key), "--out", str(att),
                        "--ledger", str(run_dir), "--ledger-key", str(ws["pub"])])
        check(code == 0, "attest --ledger signs the release of the approved run")
        statement, problems = check_release(att, pub, bundle, require_ledger=True)
        named = statement["predicate"].get("ledger", {})
        check(not problems and named.get("run") == ledger.run, "the release statement names the run")
        check([a["stage"] for a in named.get("approvals", [])] == ["static", "behaviour"],
              "it lists the spec and the agent approval")
        out = ws["root"] / "deploy"
        code = factory(["deploy", str(bundle), "--target", "compose", "--out", str(out), "--model", "ollama:llama3.2",
                        "--image", "e2e:0", "--attestation", str(att), "--public-key", str(pub), "--require-ledger"])
        check(code == 0, "deploy --require-ledger accepts it")
    finally:
        attest_module._docker = docker


def negative_cases(ws: dict, run_dir: Path, check: Check) -> None:
    from agent_pipeline.cli import main
    from agent_pipeline.signing import verified_ledger

    print("negative: a spec changed after its approval stops the run at the spec approval")
    spec = ws["src"] / "reference-agent.yaml"
    original = spec.read_bytes()
    spec.write_bytes(original + b"\n")
    r = run(ws, run_dir)
    ledger = verified_ledger(run_dir)
    check(r.code == EXIT_WAITING, "the run stops waiting for a person (exit 3)")
    statics, behaviours = ledger.stages.get("static", []), ledger.stages.get("behaviour", [])
    check(len(statics) >= 2 and statics[-1].status == "waiting-approval" and statics[-2].status == "stale",
          "the approved static revision is stale and a new one waits for approval")
    check(bool(behaviours) and behaviours[-1].status == "stale", "the agent approval is stale too")
    spec.write_bytes(original)

    print("negative: a hand-edited ledger fails verification")
    ledger_file = run_dir / "ledger.json"
    before = ledger_file.read_bytes()
    data = json.loads(before)
    data["stages"]["static"][-1]["status"] = "approved"  # what a forger wants: the spec approved without a signature
    ledger_file.write_text(json.dumps(data, indent=2), encoding="utf-8")
    check(ledger_file.read_bytes() != before, "the ledger was edited")
    check(main(["status", str(run_dir)]) == EXIT_USAGE, "status refuses the edited ledger (exit 2)")
    check(run(ws, run_dir).code == EXIT_USAGE, "run refuses the edited ledger (exit 2)")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--keep", help="use this (empty or new) directory as the workspace and keep it")
    parser.add_argument("--synthetic", action="store_true", help="use synthetic recordings even when real ones are committed")
    args = parser.parse_args(argv)

    synthetic = args.synthetic or not (REAL_RECORDINGS / "recordings.json").is_file()
    root = Path(args.keep) if args.keep else Path(tempfile.mkdtemp(prefix="pipeline-e2e-"))
    if root.exists() and any(root.iterdir()):
        print(f"error: {root} is not empty", file=sys.stderr)
        return 2
    saved = os.environ.get("AGENT_SUITE_PROVIDERS")
    import agent_providers

    resolve = agent_providers.resolve
    check, attempts = Check(), []
    try:
        print(f"recordings: {'synthetic (scripted model; no real recordings committed yet)' if synthetic else REAL_RECORDINGS}")
        ws = workspace(root, synthetic)
        if synthetic:
            make_synthetic_recordings(ws, check)
        _forbid_models(attempts)
        run_dir = slice_run(ws, check, attempts)
        release(ws, run_dir, check)
        negative_cases(ws, run_dir, check)
    finally:
        agent_providers.resolve = resolve
        if saved is None:
            os.environ.pop("AGENT_SUITE_PROVIDERS", None)
        else:
            os.environ["AGENT_SUITE_PROVIDERS"] = saved
        if not args.keep:
            shutil.rmtree(root, ignore_errors=True)
    if check.failures:
        print(f"\n{len(check.failures)} check(s) failed:", *check.failures, sep="\n  ")
        return 1
    print(f"\nall checks passed ({'synthetic' if synthetic else 'committed'} recordings, no model call)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
