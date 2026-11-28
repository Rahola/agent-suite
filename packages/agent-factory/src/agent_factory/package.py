"""The audit package: everything a reviewer or an auditor needs about one agent release, in one place (ADR 0017).

The package is a directory:

    package.json                 manifest: what is inside, what was checked when it was made, a digest of every file
    package.json.sig             optional DSSE signature of package.json
    summary.md                   for people: the gate, the risks and their controls, framework coverage, gaps
    bundle/                      the tested agent bundle, unchanged
    risk-assessment.yaml         the agent's risk assessment
    sbom.json                    optional: the image's bill of materials
    attestation.json             optional: the signed release attestation
    ledger/ledger.json(.sig)     optional: the signed run ledger of the pipeline run that approved the bundle

Nothing is written unless every check holds: the bundle is intact, the risk assessment holds
against the bundle's spec, policy and tests and is approved, every ``release`` control has its
artefact in the package, and the attestation and the ledger verify and cover this bundle.
``verify_package`` checks the same again later from the package alone. Public keys are never
taken from the package: whoever verifies gives them.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from agent_spec import load_manifest, load_policy, load_risk_assessment, load_spec, manual_risk_controls, verify_bundle
from agent_spec.ledger import LEDGER_FILE, path_sha256

from . import __version__
from .build import FactoryError, load_adapter

MANIFEST = "package.json"
SIGNATURE = MANIFEST + ".sig"
FORMAT = "agent-suite/audit-package-v0.1"
PAYLOAD_TYPE = "application/vnd.agent-suite.audit-package+json"
RISK_FILE = "risk-assessment.yaml"


def _files(directory: Path) -> dict[str, str]:
    return {p.relative_to(directory).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(directory.rglob("*"))
            if p.is_file() and not (p.parent == directory and p.name in (MANIFEST, SIGNATURE))}


def _digest(files: dict[str, str], meta: dict[str, Any]) -> str:
    payload = json.dumps({"files": files, "meta": meta}, sort_keys=True, ensure_ascii=False)
    return "sha256:" + hashlib.sha256(payload.encode()).hexdigest()


def _risk_check(bundle: Path, risk_path: Path):
    """(assessment, test names, issues) for the bundle's spec, policy and tasks."""
    from agent_testsuite.risk import case_ids, check_risk_assessment

    try:
        assessment = load_risk_assessment(risk_path)
        spec = load_spec(bundle / "agent.yaml")
        policy = load_policy(bundle / "policy.yaml") if (bundle / "policy.yaml").is_file() else None
    except (ValidationError, ValueError, OSError) as exc:
        raise FactoryError(f"the risk assessment cannot be read: {exc}") from exc
    runtime = load_manifest(bundle)["runtime"]
    adapter = load_adapter(runtime.get("adapter_module") or "agent_runtime.adapter")
    try:
        target = adapter.target(spec, runtime["tools"], bundle)
    except Exception as exc:
        raise FactoryError(f"the runtime cannot load the bundle's tools {runtime['tools']!r}: {exc}") from exc
    tasks = bundle / "tasks.yaml"
    names = case_ids(spec, target, str(tasks) if tasks.is_file() else None)
    return assessment, names, check_risk_assessment(assessment, spec, names, policy)


def write_package(bundle: str | Path, risk: str | Path, out: str | Path, *, sbom: str | Path | None = None,
                  attestation: str | Path | None = None, attestation_key: str | Path | None = None,
                  ledger_dir: str | Path | None = None, ledger_key: str | Path | None = None,
                  key: str | Path | None = None, draft: bool = False, force: bool = False) -> dict[str, Any]:
    """Check everything, then write the audit package. Raises FactoryError with every problem found."""
    bundle, risk, out = Path(bundle), Path(risk), Path(out)
    if bool(attestation) != bool(attestation_key):
        raise FactoryError("--attestation and --attestation-key go together")
    if bool(ledger_dir) != bool(ledger_key):
        raise FactoryError("--ledger and --ledger-key go together")
    if out.exists() and not out.is_dir():
        raise FactoryError(f"{out} exists and is not a directory")
    if out.exists() and any(out.iterdir()) and not force:
        raise FactoryError(f"{out} is not empty; use --force to replace it")
    target = out.resolve()
    if target.is_relative_to(bundle.resolve()):
        raise FactoryError("the package cannot be written inside the bundle")
    inside = [str(p) for p in (bundle, risk, sbom, attestation, attestation_key, ledger_dir, ledger_key, key)
              if p and Path(p).resolve().is_relative_to(target)]
    if inside:
        raise FactoryError("the package cannot be written over its own inputs", inside)

    problems = [f"bundle: {p}" for p in verify_bundle(bundle)]
    if problems:
        raise FactoryError("the audit package cannot be made", problems)
    manifest = load_manifest(bundle)
    assessment, names, issues = _risk_check(bundle, risk)
    problems += [f"risk {i.risk_id or '-'} {i.path}: {i.message}" for i in issues]
    if assessment.approval is None and not draft:
        problems.append("the risk assessment is not approved; add its approval, or make a draft package with --draft")

    given = {"sbom": bool(sbom), "attestation": bool(attestation), "ledger": bool(ledger_dir), "catalog": (bundle / "catalog.yaml").is_file()}
    for r in assessment.risks:
        for c in r.controls:
            if c.kind == "release" and not given[c.ref]:
                how = {"catalog": "build the bundle with --catalog"}.get(c.ref, f"give --{c.ref}")
                problems.append(f"risk {r.id}: the {c.ref} control has no {c.ref} in the package; {how}")

    checks: dict[str, Any] = {}
    statement = None
    if attestation:
        from .attest import check_release

        try:
            statement, att_problems = check_release(attestation, attestation_key, bundle, ledger_dir=ledger_dir, ledger_key=ledger_key)
        except FactoryError as exc:
            att_problems = [f"{exc}"] + exc.details
        problems += [f"attestation: {p}" for p in att_problems]
        if statement:
            from .attest import keyid, load_public_key

            checks["attestation_keyid"] = keyid(load_public_key(attestation_key))
            bound = statement["predicate"].get("sbom")
            if sbom and bound and bound["sha256"] != hashlib.sha256(Path(sbom).read_bytes()).hexdigest():
                problems.append("sbom: the SBOM is not the one the attestation binds")
            if sbom and not bound:
                problems.append("sbom: the attestation binds no SBOM, so nothing ties this SBOM to the image")
    if ledger_dir:
        from .ledger import release_check

        try:
            block = release_check(ledger_dir, ledger_key, bundle)
        except FactoryError as exc:
            problems += [f"ledger: {exc}: {d}" for d in exc.details] or [f"ledger: {exc}"]
        else:
            checks["ledger"] = {"run": block["run"], "pipeline_keyid": block["pipeline_keyid"],
                                "approvals": block["approvals"]}
    if problems:
        raise FactoryError("the audit package cannot be made", problems)

    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    shutil.copytree(bundle, out / "bundle")
    shutil.copyfile(risk, out / RISK_FILE)
    if sbom:
        shutil.copyfile(sbom, out / "sbom.json")
    if attestation:
        shutil.copyfile(attestation, out / "attestation.json")
    if ledger_dir:
        (out / "ledger").mkdir()
        for name in (LEDGER_FILE, LEDGER_FILE + ".sig"):
            shutil.copyfile(Path(ledger_dir) / name, out / "ledger" / name)

    report = _read_json(bundle / "report.json")
    from agent_testsuite.risk import evidence

    risks = evidence(assessment, names, report)
    (out / "summary.md").write_text(summary(manifest, assessment, risks, report, given, checks), encoding="utf-8")
    meta = {
        "agent": manifest["name"],
        "version": manifest["version"],
        "bundle_digest": manifest["digest"],
        "risk_assessment": {"version": assessment.metadata.version,
                            "approved": ({"by": assessment.approval.by, "date": assessment.approval.date.isoformat()}
                                         if assessment.approval else None),
                            "risks": {r.id: {"inherent": r.inherent, "residual": r.residual} for r in assessment.risks}},
        "draft": assessment.approval is None,
        "contents": {k: v for k, v in given.items() if k != "catalog"},
        "checks": checks,
        "builder": {"name": "agent-factory", "version": __version__},
        "created": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
    }
    files = _files(out)
    package = {"format": FORMAT, **meta, "files": files, "digest": _digest(files, meta)}
    text = json.dumps(package, indent=2, ensure_ascii=False) + "\n"
    (out / MANIFEST).write_text(text, encoding="utf-8")
    if key:
        from .attest import load_private_key, sign_envelope

        envelope = sign_envelope(text.encode("utf-8"), PAYLOAD_TYPE, load_private_key(key))
        (out / SIGNATURE).write_text(json.dumps(envelope, indent=2) + "\n", encoding="utf-8")
    return package


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def verify_package(directory: str | Path, *, key: str | Path | None = None, attestation_key: str | Path | None = None,
                   ledger_key: str | Path | None = None, hashes_only: bool = False) -> tuple[dict[str, Any], list[str]]:
    """(manifest, problems). Problems empty: the package is intact and what it holds still verifies.

    A signed part whose public key is not given is a problem, unless ``hashes_only``: then only
    the files' digests are checked and the result says so.
    """
    directory = Path(directory)
    try:
        package = json.loads((directory / MANIFEST).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return {}, [f"{directory} is not an audit package: {exc}"]
    problems: list[str] = []
    if package.get("format") != FORMAT:
        problems.append(f"unknown package format {package.get('format')!r}")
    recorded, actual = package.get("files", {}), _files(directory)
    problems += [f"file missing: {n}" for n in sorted(recorded.keys() - actual.keys())]
    problems += [f"file not in the manifest: {n}" for n in sorted(actual.keys() - recorded.keys())]
    problems += [f"file changed after packaging: {n}" for n in sorted(recorded.keys() & actual.keys()) if recorded[n] != actual[n]]
    meta = {k: v for k, v in package.items() if k not in ("format", "files", "digest")}
    if package.get("digest") != _digest(recorded, meta):
        problems.append("the manifest digest does not match its contents")
    if problems:
        return package, problems

    bundle = directory / "bundle"
    problems += [f"bundle: {p}" for p in verify_bundle(bundle)]
    if not problems and load_manifest(bundle)["digest"] != package.get("bundle_digest"):
        problems.append("bundle: it is not the bundle the manifest names")

    def need(what: str, given) -> bool:
        if given or hashes_only:
            return bool(given)
        problems.append(f"{what} is signed, but no key was given to check it")
        return False

    if (directory / SIGNATURE).is_file():
        if need(f"{MANIFEST} (--key)", key):
            from .attest import load_public_key, verify_envelope

            try:
                payload = verify_envelope(json.loads((directory / SIGNATURE).read_text(encoding="utf-8")),
                                          PAYLOAD_TYPE, load_public_key(key))
            except (FactoryError, json.JSONDecodeError) as exc:
                problems.append(f"{SIGNATURE}: {exc}")
            else:
                if payload != (directory / MANIFEST).read_bytes():
                    problems.append(f"{SIGNATURE} does not match {MANIFEST}: the manifest was changed after signing")
    elif key:
        problems.append(f"a key was given, but the package has no {SIGNATURE}")

    statement = None
    if (directory / "attestation.json").is_file() and need("attestation.json (--attestation-key)", attestation_key):
        from .attest import check_release

        try:
            statement, att = check_release(directory / "attestation.json", attestation_key, bundle)
        except FactoryError as exc:
            att = [str(exc)]
        problems += [f"attestation: {p}" for p in att]
        bound = (statement or {}).get("predicate", {}).get("sbom")
        if statement and (directory / "sbom.json").is_file() and (
                not bound or bound["sha256"] != hashlib.sha256((directory / "sbom.json").read_bytes()).hexdigest()):
            problems.append("sbom: the SBOM is not the one the attestation binds")

    if (directory / "ledger" / LEDGER_FILE).is_file() and need("the run ledger (--ledger-key)", ledger_key):
        problems += _ledger_problems(directory, ledger_key, statement)
    return package, problems


def _ledger_problems(directory: Path, ledger_key, statement) -> list[str]:
    """The packaged ledger, checked offline: signed by the pipeline key, done, and built this bundle."""
    from .ledger import LedgerSignatureError, verified_ledger

    try:
        ledger = verified_ledger(directory / "ledger", public_key_path=ledger_key)
    except LedgerSignatureError as exc:
        return [f"ledger: {exc}"]
    out = []
    if ledger.status != "done":
        out.append(f"ledger: the run is {ledger.status}, not done")
    build = ledger.latest("build")
    if build is None or not build.outputs or build.outputs[0].sha256 != path_sha256(directory / "bundle"):
        out.append("ledger: the run did not build the bundle in this package")
    named = ((statement or {}).get("predicate") or {}).get("ledger")
    if named and named.get("ledger_sha256") != hashlib.sha256((directory / "ledger" / LEDGER_FILE).read_bytes()).hexdigest():
        out.append("ledger: the attestation names another version of the run ledger")
    return out


# --- summary --------------------------------------------------------------------------------


def _cell(text: str) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ")


def summary(manifest: dict[str, Any], assessment, risks: dict[str, dict[str, Any]], report: dict[str, Any] | None,
            given: dict[str, bool], checks: dict[str, Any]) -> str:
    gate = manifest["gate"]
    lines = [f"# Audit package: {manifest['name']} {manifest['version']}", ""]
    if assessment.approval is None:
        lines += ["**Draft.** The risk assessment is not approved, so this package is not release evidence.", ""]
    lines += [
        "| | |", "|---|---|",
        f"| Bundle | `{manifest['digest']}` |",
        f"| Owner | {_cell(manifest['owner'])} |",
        f"| Policy | {gate['policy'] or 'none'} |",
        f"| Gate | passed: " + ", ".join(f"{d} {v['passed']}/{v['runs']}" for d, v in gate["domains"].items()) + " |",
        f"| Behaviour | " + (f"{gate['behaviour_model']} ({gate.get('provenance')})" if gate["behaviour_tested"]
                             else "not tested on a real model") + " |",
        f"| Risk assessment | version {assessment.metadata.version}, "
        + (f"approved by {_cell(assessment.approval.by)} on {assessment.approval.date}" if assessment.approval else "not approved") + " |",
        f"| SBOM | {'included' if given['sbom'] else 'not included'} |",
        f"| Attestation | " + (f"included, signed by `{checks['attestation_keyid']}`" if given["attestation"] else "not included") + " |",
        f"| Pipeline run | " + (f"`{checks['ledger']['run']}`, ledger signed by `{checks['ledger']['pipeline_keyid']}`"
                                if given["ledger"] else "not included") + " |",
        "",
    ]
    if checks.get("ledger", {}).get("approvals"):
        lines += ["Approvals in the run: " + "; ".join(f"{a['stage']} by {_cell(a['by'])} at {a['at']}"
                                                       for a in checks["ledger"]["approvals"]), ""]

    lines += ["## Risks", "", "| Risk | Frameworks | Inherent | Residual | Controls |", "|---|---|---|---|---|"]
    for r in assessment.risks:
        controls = []
        for c, e in zip(r.controls, risks[r.id]["controls"]):
            if c.kind == "test":
                result = f"{e['passed']}/{e['runs']}" if e["runs"] else "not run"
                controls.append(f"test `{c.ref}` ({len(e['tests'])} test(s), {result})")
            elif c.kind == "manual":
                controls.append(f"manual ({_cell(c.owner)}): {_cell(c.description)}")
            else:
                controls.append(f"{c.kind} `{c.ref}`")
        accepted = f" (accepted by {_cell(r.acceptance.by)})" if r.acceptance else ""
        lines.append(f"| {r.id} {_cell(r.title)} | {', '.join(r.frameworks) or '-'} | {r.inherent} | {r.residual}{accepted} | "
                     + "<br>".join(controls) + " |")
    lines.append("")
    if assessment.not_applicable:
        lines += ["Not applicable: " + "; ".join(f"{k}: {_cell(v)}" for k, v in assessment.not_applicable.items()), ""]

    open_items = [f"risk {rid}: {c.description} ({c.owner})" for rid, c in manual_risk_controls(assessment)]
    open_items += [f"policy {m}: a manual control of the policy" for m in gate["manual_controls"]]
    if not gate["behaviour_tested"]:
        open_items.append("behaviour has not been tested on a real model: the test controls on behaviour cases show `not run`")
    open_items += [f"no {k}" for k in ("sbom", "attestation", "ledger") if not given[k]]
    lines += ["## What still needs a person or is missing", ""] + [f"- {i}" for i in open_items or ["nothing"]] + [""]

    if report and report.get("frameworks"):
        from agent_testsuite.frameworks import coverage_markdown

        lines += coverage_markdown(report["frameworks"])
    lines += ["Check this package with `agent-factory verify-package` and the public keys you hold; "
              "never with keys taken from the package.", ""]
    return "\n".join(lines)
