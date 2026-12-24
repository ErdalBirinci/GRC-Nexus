"""Synthetic OIDC provider for unit and integration tests. No real credentials."""

import base64
import hashlib
import secrets
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

DEFAULT_CLIENT_SECRET = "synthetic-test-client-secret"


def _b64uint(value: int) -> str:
    length = max(1, (value.bit_length() + 7) // 8)
    return base64.urlsafe_b64encode(value.to_bytes(length, "big")).rstrip(b"=").decode("ascii")


@dataclass
class FakeSigningKey:
    kid: str
    private_key: rsa.RSAPrivateKey

    @classmethod
    def generate(cls, kid: str) -> "FakeSigningKey":
        return cls(
            kid=kid,
            private_key=rsa.generate_private_key(public_exponent=65537, key_size=2048),
        )

    @property
    def jwk(self) -> dict[str, object]:
        numbers = self.private_key.public_key().public_numbers()
        return {
            "kty": "RSA",
            "kid": self.kid,
            "use": "sig",
            "alg": "RS256",
            "n": _b64uint(numbers.n),
            "e": _b64uint(numbers.e),
        }


@dataclass
class AuthorizationRecord:
    code: str
    subject: str
    nonce: str
    code_challenge: str
    redirect_uri: str
    client_id: str


class FakeOidcProvider:
    """A minimal OIDC provider served through an httpx.MockTransport handler."""

    def __init__(
        self,
        *,
        issuer: str = "https://idp.example.test",
        client_id: str = "grc-nexus-test-client",
        client_secret: str = DEFAULT_CLIENT_SECRET,
    ) -> None:
        self.issuer = issuer
        self.client_id = client_id
        self.client_secret = client_secret
        self.signing_key = FakeSigningKey.generate("key-1")
        self.keys: dict[str, FakeSigningKey] = {self.signing_key.kid: self.signing_key}
        self.signature_key: FakeSigningKey | None = None
        self.codes: dict[str, AuthorizationRecord] = {}
        self.used_codes: set[str] = set()
        self.claims_override: dict[str, Any] = {}
        self.identity_claims: dict[str, dict[str, Any]] = {}
        self.remove_claims: set[str] = set()
        self.token_status = 200
        self.token_body_override: dict[str, Any] | None = None
        self.discovery_issuer = issuer
        self.discovery_status = 200
        self.jwks_status = 200
        self.fail_requests = False

    @property
    def discovery_url(self) -> str:
        return f"{self.issuer}/.well-known/openid-configuration"

    @property
    def authorization_endpoint(self) -> str:
        return f"{self.issuer}/authorize"

    @property
    def token_endpoint(self) -> str:
        return f"{self.issuer}/token"

    @property
    def jwks_uri(self) -> str:
        return f"{self.issuer}/jwks"

    def rotate(self, kid: str = "key-2") -> FakeSigningKey:
        new_key = FakeSigningKey.generate(kid)
        self.keys[kid] = new_key
        self.signing_key = new_key
        return new_key

    def authorize(
        self, authorization_url: str, *, subject: str = "dev-acme-admin"
    ) -> tuple[str, str]:
        query = parse_qs(urlsplit(authorization_url).query)
        assert query["response_type"] == ["code"]
        assert query["client_id"] == [self.client_id]
        assert query["code_challenge_method"] == ["S256"]
        redirect_uri = query["redirect_uri"][0]
        nonce = query["nonce"][0]
        state = query["state"][0]
        code_challenge = query["code_challenge"][0]
        code = f"code-{secrets.token_urlsafe(16)}"
        self.codes[code] = AuthorizationRecord(
            code=code,
            subject=subject,
            nonce=nonce,
            code_challenge=code_challenge,
            redirect_uri=redirect_uri,
            client_id=self.client_id,
        )
        return code, state

    def mint_id_token(
        self,
        *,
        subject: str = "dev-acme-admin",
        nonce: str,
        claims_override: dict[str, Any] | None = None,
        remove_claims: set[str] | None = None,
    ) -> str:
        now = int(time.time())
        claims: dict[str, Any] = {
            "iss": self.issuer,
            "sub": subject,
            "aud": self.client_id,
            "iat": now,
            "exp": now + 300,
            "nonce": nonce,
        }
        claims.update(self.identity_claims.get(subject, {}))
        claims.update(self.claims_override)
        if claims_override:
            claims.update(claims_override)
        for name in self.remove_claims | (remove_claims or set()):
            claims.pop(name, None)
        signer = self.signature_key or self.signing_key
        return jwt.encode(
            claims,
            signer.private_key,
            algorithm="RS256",
            headers={"kid": self.signing_key.kid},
        )

    def handle(self, request: httpx.Request) -> httpx.Response:
        if self.fail_requests:
            raise httpx.ConnectError("synthetic provider unavailable", request=request)
        path = request.url.path
        if path == "/.well-known/openid-configuration":
            if self.discovery_status != 200:
                return httpx.Response(self.discovery_status)
            return httpx.Response(
                200,
                json={
                    "issuer": self.discovery_issuer,
                    "authorization_endpoint": self.authorization_endpoint,
                    "token_endpoint": self.token_endpoint,
                    "jwks_uri": self.jwks_uri,
                    "end_session_endpoint": f"{self.issuer}/logout",
                },
            )
        if path == "/jwks":
            if self.jwks_status != 200:
                return httpx.Response(self.jwks_status)
            return httpx.Response(200, json={"keys": [key.jwk for key in self.keys.values()]})
        if path == "/token" and request.method == "POST":
            if self.token_status != 200:
                return httpx.Response(self.token_status, json={"error": "synthetic_error"})
            if not self._valid_client_auth(request):
                return httpx.Response(401, json={"error": "invalid_client"})
            form = parse_qs(request.content.decode("utf-8"))
            code = form.get("code", [""])[0]
            verifier = form.get("code_verifier", [""])[0]
            redirect_uri = form.get("redirect_uri", [""])[0]
            record = self.codes.get(code)
            if (
                form.get("grant_type") != ["authorization_code"]
                or record is None
                or code in self.used_codes
                or redirect_uri != record.redirect_uri
            ):
                return httpx.Response(400, json={"error": "invalid_grant"})
            digest = hashlib.sha256(verifier.encode("ascii")).digest()
            challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
            if challenge != record.code_challenge:
                return httpx.Response(400, json={"error": "invalid_grant"})
            self.used_codes.add(code)
            if self.token_body_override is not None:
                return httpx.Response(200, json=self.token_body_override)
            id_token = self.mint_id_token(subject=record.subject, nonce=record.nonce)
            return httpx.Response(
                200,
                json={
                    "access_token": "synthetic-access-token-not-stored",
                    "token_type": "Bearer",
                    "expires_in": 300,
                    "id_token": id_token,
                },
            )
        return httpx.Response(404, json={"error": "not_found"})

    def _valid_client_auth(self, request: httpx.Request) -> bool:
        header = request.headers.get("authorization", "")
        prefix = "Basic "
        if not header.startswith(prefix):
            return False
        try:
            decoded = base64.b64decode(header[len(prefix) :]).decode("utf-8")
        except (ValueError, UnicodeDecodeError):
            return False
        client_id, separator, secret = decoded.partition(":")
        return bool(separator) and client_id == self.client_id and secret == self.client_secret
