"""Software bill of materials and signed release attestations for agent images.

SBOM: CycloneDX 1.5 JSON listing the Debian and Python packages inside the image.

Attestation: an in-toto Statement v1 in a DSSE envelope, signed with Ed25519.
Its subjects are the image's config digest and, once pushed, its registry
digests; its predicate binds the image to the tested bundle (digest, spec,
policy, gate) and to the SBOM. Deployment can require a valid attestation.

Both are standard formats, so other tools can read them. Key handling is
deliberately simple: a key pair in files. For registries, Sigstore/cosign is the
usual way to publish signatures; this module covers signing before and without
a registry.
"""

from __future__ import annotations

from contextlib import contextmanager

import hashlib
import json
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from agent_spec import load_manifest, verify_bundle

from . import __version__
from .build import FactoryError
from .signing import keyid, load_private_key, load_public_key, sign_envelope, verify_envelope

PAYLOAD_TYPE = "application/vnd.in-toto+json"
STATEMENT_TYPE = "https://in-toto.io/Statement/v1"
PREDICATE_TYPE = "https://github.com/Rahola/agent-suite/attestation/agent-release/v0.1"

SBOM_SCRIPT = r"""
import json, importlib.metadata as md, os
out = {"python": sorted({(d.metadata["Name"], d.version) for d in md.distributions() if d.metadata["Name"]}), "deb": []}
path = "/var/lib/dpkg/status"
if os.path.exists(path):
    pkg = {}
    for line in open(path, encoding="utf-8", errors="replace").read().split("\n") + [""]:
        if not line.strip():
            if pkg.get("Status", "").endswith("installed") and "Package" in pkg:
                out["deb"].append((pkg["Package"], pkg.get("Version", ""), pkg.get("Architecture", "")))
            pkg = {}
        elif ":" in line and not line.startswith(" "):
            k, _, v = line.partition(":"); pkg[k] = v.strip()
print(json.dumps(out))
"""


_runner = None  # see use_docker


def use_docker(runner):
    """Replace how ``docker`` is called: ``runner(*args)`` returns its stdout. Returns the previous runner.

    For tests (fake image digests without Docker) and for another container engine. ``None`` restores
    the default, which runs the ``docker`` command.
    """
    global _runner
    previous, _runner = _runner, runner
    return previous


@contextmanager
def docker_runner(runner):
    """``use_docker`` for the length of a ``with`` block; the previous runner is restored even if the block fails."""
    previous = use_docker(runner)
    try:
        yield runner
    finally:
        use_docker(previous)


def _docker(*args: str) -> str:
    if _runner is not None:
        return _runner(*args)
    if shutil.which("docker") is None:
        raise FactoryError("docker is not installed")
    done = subprocess.run(["docker", *args], capture_output=True, text=True)
    if done.returncode != 0:
        raise FactoryError(f"docker {args[0]} failed: {(done.stderr or done.stdout).strip()[-300:]}")
    return done.stdout


def image_digests(image: str) -> dict[str, Any]:
    """The image's config digest (local, always present) and registry digests (after a push)."""
    data = json.loads(_docker("image", "inspect", image))[0]
    return {"id": data["Id"], "repo_digests": data.get("RepoDigests") or []}


# --- SBOM -------------------------------------------------------------------------------


def sbom(image: str) -> dict[str, Any]:
    """A CycloneDX SBOM of ``image``, read inside it without network. ``use_docker`` replaces how docker is called."""
    digests = image_digests(image)
    raw = _docker("run", "--rm", "--network", "none", "--entrypoint", "python", image, "-c", SBOM_SCRIPT)
    found = json.loads(raw.strip().splitlines()[-1])
    components = [
        {"type": "library", "name": n, "version": v, "purl": f"pkg:pypi/{n.lower().replace('_', '-')}@{v}"}
        for n, v in found["python"]
    ] + [
        {"type": "library", "name": n, "version": v, "purl": f"pkg:deb/debian/{n}@{v}" + (f"?arch={a}" if a else "")}
        for n, v, a in found["deb"]
    ]
    return {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "version": 1,
        "metadata": {
            "timestamp": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
            "tools": [{"vendor": "agent-suite", "name": "agent-factory", "version": __version__}],
            "component": {"type": "container", "name": image, "version": digests["id"]},
        },
        "components": sorted(components, key=lambda c: c["purl"]),
    }


# --- attestations -----------------------------------------------------------------------


def attest(image: str, bundle: str | Path, key_path: str | Path, sbom_path: str | Path | None = None,
           ledger_dir: str | Path | None = None, ledger_key: str | Path | None = None) -> dict[str, Any]:
    """Sign a statement binding ``image`` to ``bundle``. With ``ledger_dir`` and ``ledger_key`` the run that
    approved the bundle is checked first and named in the statement (ADR 0016)."""
    if bool(ledger_dir) != bool(ledger_key):
        raise FactoryError("--ledger and --ledger-key go together")
    problems = verify_bundle(bundle)
    if problems:
        raise FactoryError("the bundle cannot be attested", problems)
    ledger_block = None
    if ledger_dir:
        from .ledger import release_check

        ledger_block = release_check(ledger_dir, ledger_key, bundle)
    manifest = load_manifest(bundle)
    digests = image_digests(image)
    subjects = [{"name": image, "digest": {"sha256": digests["id"].split(":", 1)[1]}}]
    for repo_digest in digests["repo_digests"]:
        name, _, digest = repo_digest.partition("@")
        subjects.append({"name": name, "digest": {"sha256": digest.split(":", 1)[1]}})
    predicate = {
        "bundle": {"name": manifest["name"], "version": manifest["version"], "digest": manifest["digest"]},
        "spec_sha256": manifest["gate"]["spec_sha256"],
        "policy": manifest["gate"]["policy"],
        "gate": {k: manifest["gate"][k] for k in ("passed", "domains", "manual_controls", "behaviour_tested")},
        "runtime": manifest["runtime"]["adapter"],
        "builder": {"name": "agent-factory", "version": __version__},
        "attested": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
    }
    if ledger_block:
        predicate["ledger"] = ledger_block
    if sbom_path:
        predicate["sbom"] = {"sha256": hashlib.sha256(Path(sbom_path).read_bytes()).hexdigest(), "format": "CycloneDX 1.5"}
    statement = {"_type": STATEMENT_TYPE, "subject": subjects, "predicateType": PREDICATE_TYPE, "predicate": predicate}
    payload = json.dumps(statement, sort_keys=True, separators=(",", ":")).encode()
    return sign_envelope(payload, PAYLOAD_TYPE, load_private_key(key_path))


def verify(envelope: dict[str, Any], public_key_path: str | Path) -> dict[str, Any]:
    """The statement, if the envelope is signed by this key. Raises FactoryError otherwise."""
    payload = verify_envelope(envelope, PAYLOAD_TYPE, load_public_key(public_key_path), what="attestation")
    try:
        statement = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise FactoryError("the attestation is not an agent release statement") from exc
    if not isinstance(statement, dict) or statement.get("_type") != STATEMENT_TYPE or statement.get("predicateType") != PREDICATE_TYPE:
        raise FactoryError("the attestation is not an agent release statement")
    return statement


def subject_digests(statement: dict[str, Any]) -> set[str]:
    return {"sha256:" + s["digest"]["sha256"] for s in statement.get("subject", [])}


def check_release(envelope_path: str | Path, public_key_path: str | Path, bundle: str | Path | None = None,
                  image: str | None = None, local_image: bool = False, require_ledger: bool = False,
                  ledger_dir: str | Path | None = None, ledger_key: str | Path | None = None) -> tuple[dict[str, Any], list[str]]:
    """Verify an attestation and that it covers this bundle and image. Returns (statement, problems).

    ``require_ledger``: the statement must name the approved run behind the release (ADR 0016). On
    its own that rests on the release key: whoever holds it could name any run. With ``ledger_dir``
    and ``ledger_key`` the named run is checked again against its signed ledger, as at attest time.
    """
    try:
        envelope = json.loads(Path(envelope_path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise FactoryError(f"cannot read the attestation: {exc}") from exc
    statement = verify(envelope, public_key_path)
    problems = []
    predicate = statement["predicate"]
    if bundle is not None:
        problems += verify_bundle(bundle)
        digest = load_manifest(bundle)["digest"]
        if predicate["bundle"]["digest"] != digest:
            problems.append(f"the attestation is for bundle {predicate['bundle']['digest']}, not {digest}")
    if image is not None:
        if "@sha256:" in image:
            if "sha256:" + image.split("@sha256:", 1)[1] not in subject_digests(statement):
                problems.append(f"image {image} is not a subject of the attestation")
        elif local_image:
            if image_digests(image)["id"] not in subject_digests(statement):
                problems.append(f"local image {image} is not the image that was attested")
        else:
            problems.append(f"image {image} is not pinned by digest, so it cannot be matched to the attestation")
    if not predicate.get("gate", {}).get("passed"):
        problems.append("the attested bundle did not pass its gate")
    named = predicate.get("ledger")
    if (require_ledger or ledger_dir) and not named:
        problems.append("the attestation names no approved pipeline run; attest with --ledger RUN_DIR --ledger-key PIPELINE_PUB")
    elif ledger_dir:
        problems += _same_run(named, ledger_dir, ledger_key, bundle)
    return statement, problems


def _same_run(named: dict[str, Any], ledger_dir: str | Path, ledger_key: str | Path | None, bundle) -> list[str]:
    """Problems if the run the statement names is not this run, as its signed ledger stands now."""
    from .ledger import release_check

    if not ledger_key:
        return ["--ledger needs --ledger-key, the pipeline's public key"]
    if bundle is None:
        return ["checking the run needs the bundle"]
    try:
        current = release_check(ledger_dir, ledger_key, bundle)
    except FactoryError as exc:
        return [f"{exc}: {d}" for d in exc.details] or [str(exc)]
    return [f"the attestation names {key} {named.get(key)!r}, but the run's ledger has {current[key]!r}"
            for key in ("run", "ledger_sha256", "pipeline_keyid") if named.get(key) != current[key]]


def release_record(envelope_path: str | Path, public_key_path: str | Path, bundle: str | Path, image: str,
                   local_image: bool, require_ledger: bool = False, ledger_dir: str | Path | None = None,
                   ledger_key: str | Path | None = None) -> dict[str, Any]:
    """What a deployment records about its attestation; refuses one that does not cover the bundle and image."""
    statement, problems = check_release(envelope_path, public_key_path, bundle, image, local_image=local_image,
                                        require_ledger=require_ledger, ledger_dir=ledger_dir, ledger_key=ledger_key)
    if problems:
        raise FactoryError("the attestation does not cover this deployment", problems)
    record = {"keyid": keyid(load_public_key(public_key_path)),
              "subjects": sorted(f"sha256:{s['digest']['sha256']}" for s in statement["subject"])}
    ledger = statement["predicate"].get("ledger")
    if ledger:
        record["run"] = {"run": ledger["run"], "ledger_sha256": ledger["ledger_sha256"],
                         "checked_against_ledger": bool(ledger_dir)}
    return record
