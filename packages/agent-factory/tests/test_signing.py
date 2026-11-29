"""ADR 0020, S4: one place for Ed25519 keys and DSSE envelopes, and an exported seam for the Docker call."""

from __future__ import annotations

import base64
import json

import pytest

from agent_factory import FactoryError, keygen, keyid, load_private_key, load_public_key, sign_envelope, use_docker, verify_envelope, docker_runner
from agent_factory import attest as attest_module


@pytest.fixture
def keys(tmp_path):
    private, public = keygen(tmp_path / "k")
    return load_private_key(private), load_public_key(public)


def test_an_envelope_round_trips_and_names_what_it_is(keys):
    private, public = keys
    env = sign_envelope(b"hello", "application/x-test", private)
    assert verify_envelope(env, "application/x-test", public) == b"hello"
    assert env["signatures"][0]["keyid"] == keyid(public)
    with pytest.raises(FactoryError, match="the ledger is not of type"):
        verify_envelope(env, "application/x-other", public, what="ledger")
    forged = {**env, "payload": base64.b64encode(b"hellO").decode()}
    with pytest.raises(FactoryError, match="the attestation signature is not valid"):
        verify_envelope(forged, "application/x-test", public, what="attestation")


def test_another_key_is_refused(keys, tmp_path):
    private, _ = keys
    _, other = keygen(tmp_path / "other")
    with pytest.raises(FactoryError, match="is not signed by key"):
        verify_envelope(sign_envelope(b"x", "t", private), "t", load_public_key(other))


def test_an_attestation_must_be_a_release_statement(tmp_path):
    private, public = keygen(tmp_path / "pair")  # attest.verify loads the public key from its file
    env = sign_envelope(json.dumps({"_type": "something else"}).encode(), attest_module.PAYLOAD_TYPE, load_private_key(private))
    with pytest.raises(FactoryError, match="not an agent release statement"):
        attest_module.verify(env, public)


def test_use_docker_replaces_and_restores_the_runner():
    calls = []
    fake = lambda *args: calls.append(args) or json.dumps([{"Id": "sha256:" + "1" * 64}])  # noqa: E731
    previous = use_docker(fake)
    try:
        assert attest_module.image_digests("img:1") == {"id": "sha256:" + "1" * 64, "repo_digests": []}
        assert calls == [("image", "inspect", "img:1")]
    finally:
        assert use_docker(previous) is fake  # hands back the runner it replaces


def test_docker_runner_restores_the_previous_runner_even_when_the_block_fails():
    from agent_factory import attest

    def fake(*args):
        return "[]"

    before = attest._runner
    with pytest.raises(RuntimeError):
        with docker_runner(fake):
            assert attest._docker("image", "inspect", "x") == "[]"
            raise RuntimeError("the test failed")
    assert attest._runner is before
