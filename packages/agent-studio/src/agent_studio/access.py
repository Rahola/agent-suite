"""Who the user is: a Cloudflare Access JWT, checked by the studio itself (ADR 0019 decision 3).

Cloudflare Access signs users in and sends a JWT in ``Cf-Access-Jwt-Assertion``. The studio does
not rely on the tunnel having checked it: it verifies the RS256 signature against the team's
published keys, the issuer, the audience (the studio's Access application) and the expiry.
"""

from __future__ import annotations

import base64
import json
import threading
import time
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable

HEADER = "Cf-Access-Jwt-Assertion"
LEEWAY = 60  # seconds of clock difference tolerated for exp and nbf
KEYS_TTL = 3600


class AccessError(ValueError):
    """The request does not carry a valid Access token."""


def _b64(part: str) -> bytes:
    return base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))


def _fetch(url: str) -> dict[str, Any]:
    with urllib.request.urlopen(url, timeout=10) as response:
        return json.loads(response.read())


@dataclass
class AccessVerifier:
    """Checks Access JWTs for one team and one application audience."""

    team: str  # <team> in <team>.cloudflareaccess.com
    audience: str  # the Access application's AUD tag
    fetch: Callable[[str], dict[str, Any]] = _fetch
    now: Callable[[], float] = time.time
    _keys: dict[str, Any] = field(default_factory=dict)
    _fetched: float = 0.0
    _lock: threading.Lock = field(default_factory=threading.Lock)

    @property
    def issuer(self) -> str:
        return f"https://{self.team}.cloudflareaccess.com"

    def _key(self, kid: str):
        from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicNumbers

        with self._lock:
            if kid not in self._keys or self.now() - self._fetched > KEYS_TTL:
                try:
                    jwks = self.fetch(f"{self.issuer}/cdn-cgi/access/certs")
                except Exception as exc:  # network or JSON: the user cannot be checked, so is refused
                    raise AccessError(f"cannot fetch the Access keys: {exc}") from exc
                keys = {}
                for k in jwks.get("keys", []):
                    if k.get("kty") == "RSA" and k.get("kid"):
                        numbers = RSAPublicNumbers(int.from_bytes(_b64(k["e"]), "big"), int.from_bytes(_b64(k["n"]), "big"))
                        keys[k["kid"]] = numbers.public_key()
                self._keys, self._fetched = keys, self.now()
            key = self._keys.get(kid)
        if key is None:
            raise AccessError("the token is signed with a key the team does not publish")
        return key

    def verify(self, token: str) -> str:
        """The signed-in user's e-mail, if ``token`` is valid. Raises AccessError otherwise."""
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import padding

        try:
            head_b64, body_b64, sig_b64 = token.split(".")
            header, claims, signature = json.loads(_b64(head_b64)), json.loads(_b64(body_b64)), _b64(sig_b64)
        except (ValueError, json.JSONDecodeError) as exc:
            raise AccessError("the token is not a JWT") from exc
        if not isinstance(header, dict) or header.get("alg") != "RS256":
            raise AccessError("the token must be signed with RS256")
        try:
            self._key(str(header.get("kid", ""))).verify(signature, f"{head_b64}.{body_b64}".encode(),
                                                          padding.PKCS1v15(), hashes.SHA256())
        except InvalidSignature as exc:
            raise AccessError("the token's signature is not valid") from exc
        if not isinstance(claims, dict):
            raise AccessError("the token has no claims")
        if claims.get("iss") != self.issuer:
            raise AccessError(f"the token is from {claims.get('iss')!r}, not {self.issuer}")
        aud = claims.get("aud")
        if self.audience not in (aud if isinstance(aud, list) else [aud]):
            raise AccessError("the token is for another Access application")
        now = self.now()
        if not isinstance(claims.get("exp"), (int, float)) or claims["exp"] + LEEWAY < now:
            raise AccessError("the token has expired")
        if isinstance(claims.get("nbf"), (int, float)) and claims["nbf"] - LEEWAY > now:
            raise AccessError("the token is not valid yet")
        email = claims.get("email")
        if not isinstance(email, str) or "@" not in email:
            raise AccessError("the token names no user")
        return email.lower()
