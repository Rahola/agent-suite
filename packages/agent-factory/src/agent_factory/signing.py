"""Ed25519 keys and DSSE envelopes: the signing primitives every signed file in agent-suite uses (ADR 0020, S4).

Release attestations, run ledgers, pipeline approvals, budget confirmations and audit packages are
all DSSE envelopes signed with Ed25519. This is the one place that makes and checks them; other
packages use it through ``agent_factory``'s public names. ``agent-spec`` stays free of cryptography
(ADR 0015).
"""

from __future__ import annotations

import base64
import hashlib
import os
from pathlib import Path
from typing import Any

from .build import FactoryError


def _crypto():
    try:
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
    except ImportError as exc:
        raise FactoryError('signing needs the cryptography package: pip install "agentsuite-factory[sign]"') from exc
    return serialization, Ed25519PrivateKey, Ed25519PublicKey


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


def verify_envelope(envelope: dict[str, Any], payload_type: str, public_key, what: str = "envelope") -> bytes:
    """The payload, if ``envelope`` has this type and a valid signature by ``public_key``. Raises FactoryError otherwise.

    ``what`` names the envelope in the error messages (an attestation, a ledger signature, ...).
    """
    from cryptography.exceptions import InvalidSignature

    if not isinstance(envelope, dict) or envelope.get("payloadType") != payload_type:
        raise FactoryError(f"the {what} is not of type {payload_type}")
    try:
        payload = base64.b64decode(envelope["payload"], validate=True)
    except (KeyError, TypeError, ValueError) as exc:
        raise FactoryError(f"the {what} payload is not valid base64") from exc
    wanted = keyid(public_key)
    for signature in envelope.get("signatures") or []:
        if not isinstance(signature, dict) or signature.get("keyid") != wanted:
            continue
        try:
            public_key.verify(base64.b64decode(signature["sig"], validate=True), pae(payload_type, payload))
        except (InvalidSignature, KeyError, TypeError, ValueError) as exc:
            raise FactoryError(f"the {what} signature is not valid") from exc
        return payload
    raise FactoryError(f"the {what} is not signed by key {wanted}")


