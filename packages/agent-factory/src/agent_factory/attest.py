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

import base64
import hashlib
import json
import os
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from agent_spec import load_manifest, verify_bundle

from . import __version__
from .build import FactoryError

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


def _crypto():
    try:
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
    except ImportError as exc:
        raise FactoryError('signing needs the cryptography package: pip install "agentsuite-factory[sign]"') from exc
    return serialization, Ed25519PrivateKey, Ed25519PublicKey


def _docker(*args: str, run=subprocess.run) -> str:
    if shutil.which("docker") is None:
        raise FactoryError("docker is not installed")
    done = run(["docker", *args], capture_output=True, text=True)
    if done.returncode != 0:
        raise FactoryError(f"docker {args[0]} failed: {(done.stderr or done.stdout).strip()[-300:]}")
    return done.stdout


def image_digests(image: str) -> dict[str, Any]:
    """The image's config digest (local, always present) and registry digests (after a push)."""
    data = json.loads(_docker("image", "inspect", image))[0]
    return {"id": data["Id"], "repo_digests": data.get("RepoDigests") or []}


# --- keys -------------------------------------------------------------------------------


def keygen(out_dir: str | Path, name: str = "signing") -> tuple[Path, Path]:
    serialization, Ed25519PrivateKey, _ = _crypto()
    out_dir = Path(out_dir)
    private, public = out_dir / f"{name}.key", out_dir / f"{name}.pub"
    if private.exists() or public.exists():
        raise FactoryError(f"{private} or {public} exists; refusing to overwrite a key")
    out_dir.mkdir(parents=True, exist_ok=True)
    key = Ed25519PrivateKey.generate()
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    fd = os.open(private, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)  # never readable by others, even briefly
    with os.fdopen(fd, "wb") as handle:
        handle.write(pem)
    public.write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
    return private, public


def load_private_key(path: str | Path):
    """An Ed25519 private key from a PEM file. Raises FactoryError otherwise."""
    serialization, Ed25519PrivateKey, _ = _crypto()
    try:
        key = serialization.load_pem_private_key(Path(path).read_bytes(), password=None)
    except (OSError, ValueError, TypeError) as exc:
        raise FactoryError(f"cannot read the private key {path}: {exc}") from exc
    if not isinstance(key, Ed25519PrivateKey):
        raise FactoryError(f"{path} is not an Ed25519 private key")
    return key


def load_public_key(path: str | Path):
    """An Ed25519 public key from a PEM file. Raises FactoryError otherwise."""
    serialization, _, Ed25519PublicKey = _crypto()
    try:
        key = serialization.load_pem_public_key(Path(path).read_bytes())
    except (OSError, ValueError) as exc:
        raise FactoryError(f"cannot read the public key {path}: {exc}") from exc
    if not isinstance(key, Ed25519PublicKey):
        raise FactoryError(f"{path} is not an Ed25519 public key")
    return key


def keyid(public_key) -> str:
    serialization, _, _ = _crypto()
    raw = public_key.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return "ed25519:" + hashlib.sha256(raw).hexdigest()[:16]


def pae(payload_type: str, payload: bytes) -> bytes:
    """DSSE pre-authentication encoding: what is actually signed."""
    t = payload_type.encode()
    return b"DSSEv1 %d %s %d %s" % (len(t), t, len(payload), payload)


def sign_envelope(payload: bytes, payload_type: str, private_key) -> dict[str, Any]:
    """A DSSE envelope over ``payload``, signed with an Ed25519 private key."""
    return {
        "payloadType": payload_type,
        "payload": base64.b64encode(payload).decode(),
        "signatures": [{"keyid": keyid(private_key.public_key()),
                        "sig": base64.b64encode(private_key.sign(pae(payload_type, payload))).decode()}],
    }


def verify_envelope(envelope: dict[str, Any], payload_type: str, public_key) -> bytes:
    """The payload, if ``envelope`` has this type and a valid signature by ``public_key``. Raises FactoryError otherwise."""
    from cryptography.exceptions import InvalidSignature

    if not isinstance(envelope, dict) or envelope.get("payloadType") != payload_type:
        raise FactoryError(f"the envelope is not of type {payload_type}")
    try:
        payload = base64.b64decode(envelope["payload"], validate=True)
    except (KeyError, TypeError, ValueError) as exc:
        raise FactoryError("the envelope payload is not valid base64") from exc
    wanted = keyid(public_key)
    for signature in envelope.get("signatures") or []:
        if not isinstance(signature, dict) or signature.get("keyid") != wanted:
            continue
        try:
            public_key.verify(base64.b64decode(signature["sig"], validate=True), pae(payload_type, payload))
        except (InvalidSignature, KeyError, TypeError, ValueError) as exc:
            raise FactoryError("the signature is not valid") from exc
        return payload
    raise FactoryError(f"the envelope is not signed by key {wanted}")


# --- SBOM -------------------------------------------------------------------------------


def sbom(image: str, run=subprocess.run) -> dict[str, Any]:
    digests = image_digests(image)
    raw = _docker("run", "--rm", "--network", "none", "--entrypoint", "python", image, "-c", SBOM_SCRIPT, run=run)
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
    from cryptography.exceptions import InvalidSignature

    key = load_public_key(public_key_path)
    if envelope.get("payloadType") != PAYLOAD_TYPE:
        raise FactoryError("not an in-toto attestation")
    try:
        payload = base64.b64decode(envelope["payload"], validate=True)
    except (KeyError, ValueError) as exc:
        raise FactoryError("the attestation payload is not valid base64") from exc
    wanted = keyid(key)
    for signature in envelope.get("signatures", []):
        if signature.get("keyid") != wanted:
            continue
        try:
            key.verify(base64.b64decode(signature["sig"]), pae(PAYLOAD_TYPE, payload))
        except (InvalidSignature, ValueError, KeyError) as exc:
            raise FactoryError("the attestation signature is not valid") from exc
        statement = json.loads(payload)
        if statement.get("_type") != STATEMENT_TYPE or statement.get("predicateType") != PREDICATE_TYPE:
            raise FactoryError("the attestation is not an agent release statement")
        return statement
    raise FactoryError(f"the attestation is not signed by key {wanted}")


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
