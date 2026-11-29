"""ADR 0019 decision 3: the studio checks Cloudflare Access's JWT itself."""

from __future__ import annotations

import base64
import json

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from agent_studio.access import AccessError, AccessVerifier

NOW = 1_800_000_000


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def jwk(key, kid: str) -> dict:
    n = key.public_key().public_numbers()
    return {"kty": "RSA", "kid": kid, "e": b64(n.e.to_bytes(3, "big")), "n": b64(n.n.to_bytes((n.n.bit_length() + 7) // 8, "big"))}


def token(key, kid="k1", alg="RS256", **claims) -> str:
    body = {"iss": "https://team.cloudflareaccess.com", "aud": ["AUD"], "email": "You@Example.com", "exp": NOW + 600,
            "nbf": NOW - 10, **claims}
    head = b64(json.dumps({"alg": alg, "kid": kid}).encode()) + "." + b64(json.dumps(body).encode())
    return head + "." + b64(key.sign(head.encode(), padding.PKCS1v15(), hashes.SHA256()))


@pytest.fixture(scope="module")
def key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture
def verifier(key):
    calls = []

    def fetch(url):
        calls.append(url)
        return {"keys": [jwk(key, "k1")]}

    v = AccessVerifier("team", "AUD", fetch=fetch, now=lambda: NOW)
    v.calls = calls
    return v


def test_a_valid_token_names_the_user(verifier, key):
    assert verifier.verify(token(key)) == "you@example.com"
    assert verifier.calls == ["https://team.cloudflareaccess.com/cdn-cgi/access/certs"]
    verifier.verify(token(key))
    assert len(verifier.calls) == 1  # keys are cached


@pytest.mark.parametrize("claims, message", [
    ({"aud": ["OTHER"]}, "another Access application"),
    ({"iss": "https://evil.cloudflareaccess.com"}, "not https://team"),
    ({"exp": NOW - 3600}, "expired"),
    ({"nbf": NOW + 3600}, "not valid yet"),
    ({"email": None}, "names no user"),
])
def test_wrong_claims_are_refused(verifier, key, claims, message):
    with pytest.raises(AccessError, match=message):
        verifier.verify(token(key, **claims))


def test_another_key_or_a_changed_token_is_refused(verifier, key):
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    with pytest.raises(AccessError, match="signature is not valid"):
        verifier.verify(token(other))
    with pytest.raises(AccessError, match="key the team does not publish"):
        verifier.verify(token(key, kid="k9"))
    head, body, sig = token(key).split(".")
    forged = json.loads(base64.urlsafe_b64decode(body + "==="))
    forged["email"] = "boss@example.com"
    with pytest.raises(AccessError, match="signature is not valid"):
        verifier.verify(f"{head}.{b64(json.dumps(forged).encode())}.{sig}")


@pytest.mark.parametrize("bad", ["", "a.b", "not.a.jwt"])
def test_garbage_is_refused(verifier, bad):
    with pytest.raises(AccessError):
        verifier.verify(bad)


def test_only_rs256_is_accepted(verifier, key):
    head = b64(json.dumps({"alg": "none", "kid": "k1"}).encode()) + "." + b64(json.dumps({"email": "a@b.c"}).encode())
    with pytest.raises(AccessError, match="RS256"):
        verifier.verify(head + ".")


def test_keys_that_cannot_be_fetched_refuse_the_user(key):
    def down(url):
        raise OSError("unreachable")

    with pytest.raises(AccessError, match="cannot fetch the Access keys"):
        AccessVerifier("team", "AUD", fetch=down, now=lambda: NOW).verify(token(key))


def test_the_studio_checks_what_the_cloudflare_edge_says_it_should():
    """The edge describes the identity check (ADR 0020, S5c); the studio's own verifier must agree with it."""
    from agent_ops import CLOUDFLARE
    from agent_studio.access import HEADER

    check = CLOUDFLARE.identity({"team_name": "example-team"}, {"audience": "aud-tag"})
    verifier = AccessVerifier("example-team", "aud-tag")
    assert (check.header, check.issuer, check.audience) == (HEADER, verifier.issuer, verifier.audience)
    assert check.keys_url == f"{verifier.issuer}/cdn-cgi/access/certs"
