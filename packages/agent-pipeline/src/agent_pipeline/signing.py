"""Signing the ledger with the pipeline's key (ADR 0015 decision 10).

After every write, the runner signs the exact bytes of ``ledger.json`` and writes
``ledger.json.sig``, a DSSE envelope. ``run`` and ``status`` verify it before they
read anything. The public half of the pipeline key is kept beside the ledger as
``ledger.pub`` so that ``status`` can verify without the private key; ``run``
always checks that the ledger was signed by the key it is given.

The signing itself is the factory's Ed25519 DSSE signing, reused.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from agent_factory.attest import keyid, load_private_key, load_public_key, sign_envelope, verify_envelope
from agent_factory.build import FactoryError
from agent_spec.ledger import LEDGER_FILE, Ledger, ledger_text, load_ledger, write_ledger

PAYLOAD_TYPE = "application/vnd.agent-suite.run-ledger+json"
SIGNATURE_FILE = LEDGER_FILE + ".sig"
PUBLIC_KEY_FILE = "ledger.pub"


class SignatureError(ValueError):
    """The ledger's signature is missing, does not verify, or was made with another key."""


def _repository_roots(*starts: Path) -> list[Path]:
    roots = []
    for start in starts:
        for folder in (start, *start.parents):
            if (folder / ".git").exists():
                roots.append(folder)
                break
    return roots


def check_key_location(key: Path, *within: Path) -> None:
    """Refuse a private key inside a repository (ADR 0015 decision 9).

    ``within`` are directories whose repository the key must not be in, typically the
    pipeline file's directory and the current directory.
    """
    key = key.resolve()
    for root in _repository_roots(*(p.resolve() for p in within), key.parent):
        if root in key.parents:
            raise SignatureError(
                f"the signing key {key} is inside the repository {root}; keep private keys outside any "
                "repository (make one with `agent-factory keygen --out <a folder outside the repository>`)"
            )


def _write_atomic(path: Path, data: bytes) -> None:
    """Write through a temporary file in the same directory and rename it, like ``write_ledger``."""
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


class LedgerSigner:
    """Writes the ledger through the ledger library, then signs it with the pipeline's private key."""

    def __init__(self, key_path: str | Path):
        try:
            self._key = load_private_key(key_path)
        except FactoryError as exc:
            raise SignatureError(str(exc)) from exc
        self.keyid = keyid(self._key.public_key())

    def public_pem(self) -> bytes:
        from cryptography.hazmat.primitives import serialization

        return self._key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)

    def save(self, ledger: Ledger, run_dir: str | Path) -> Path:
        run_dir = Path(run_dir)
        path = write_ledger(ledger, run_dir)
        envelope = sign_envelope(path.read_bytes(), PAYLOAD_TYPE, self._key)
        _write_atomic(run_dir / SIGNATURE_FILE, (json.dumps(envelope, indent=2) + "\n").encode("utf-8"))
        public = run_dir / PUBLIC_KEY_FILE
        if not public.exists():
            public.write_bytes(self.public_pem())
        return path

    def open(self, run_dir: str | Path) -> Ledger:
        """Read an existing ledger, after checking that this key signed exactly its bytes."""
        return verified_ledger(run_dir, public_key=self._key.public_key())


def verified_ledger(run_dir: str | Path, public_key=None, public_key_path: str | Path | None = None) -> Ledger:
    """The ledger in ``run_dir``, if ``ledger.json.sig`` verifies over its exact bytes. Raises SignatureError otherwise.

    The key is ``public_key``, else ``public_key_path``, else the ``ledger.pub`` stored in the run directory.
    """
    run_dir = Path(run_dir)
    ledger_file, sig_file = run_dir / LEDGER_FILE, run_dir / SIGNATURE_FILE
    if not ledger_file.is_file():
        raise SignatureError(f"no ledger at {ledger_file}")
    if not sig_file.is_file():
        raise SignatureError(f"{ledger_file} has no signature ({SIGNATURE_FILE} is missing); the ledger cannot be trusted")
    try:
        if public_key is None:
            public_key = load_public_key(public_key_path or run_dir / PUBLIC_KEY_FILE)
        envelope = json.loads(sig_file.read_text(encoding="utf-8"))
        payload = verify_envelope(envelope, PAYLOAD_TYPE, public_key)
    except (FactoryError, json.JSONDecodeError, OSError) as exc:
        raise SignatureError(f"the signature of {ledger_file} does not verify: {exc}") from exc
    if payload != ledger_file.read_bytes():
        raise SignatureError(f"the signature of {ledger_file} does not match its contents: the ledger was changed after it was signed")
    ledger = load_ledger(ledger_file)
    if ledger_text(ledger).encode("utf-8") != payload:
        raise SignatureError(f"{ledger_file} is not in the form the runner writes")
    return ledger
