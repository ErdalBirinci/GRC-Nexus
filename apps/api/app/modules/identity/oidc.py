"""OIDC authorization code flow with PKCE and strict ID token validation."""

import asyncio
import base64
import hashlib
import hmac
import secrets
import time
from dataclasses import dataclass
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx
import jwt

from app.core.config import AppEnvironment, Settings

ALLOWED_SIGNING_ALGORITHMS = frozenset(
    {
        "RS256",
        "RS384",
        "RS512",
        "PS256",
        "PS384",
        "PS512",
        "ES256",
        "ES384",
        "ES512",
    }
)


class OidcError(Exception):
    """Base error for OIDC flow failures."""


class OidcUnavailableError(OidcError):
    """The provider or its configuration is unavailable. Maps to HTTP 503."""


class OidcLoginError(OidcError):
    """The login response or token is invalid. Maps to HTTP 401."""


@dataclass(frozen=True)
class OidcDiscovery:
    issuer: str
    authorization_endpoint: str
    token_endpoint: str
    jwks_uri: str
    end_session_endpoint: str | None


@dataclass(frozen=True)
class OidcIdentity:
    subject: str
    email: str | None
    email_verified: bool
    display_name: str | None


def generate_opaque_token() -> str:
    return secrets.token_urlsafe(32)


def generate_pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def _validate_endpoint(value: object, name: str, *, allow_http: bool) -> str:
    if not isinstance(value, str) or not value:
        raise OidcUnavailableError(f"OIDC discovery is missing {name}.")
    parsed = urlsplit(value)
    allowed_schemes = {"http", "https"} if allow_http else {"https"}
    if (
        parsed.scheme not in allowed_schemes
        or not parsed.netloc
        or parsed.hostname is None
        or parsed.username is not None
        or parsed.password is not None
        or parsed.fragment
    ):
        raise OidcUnavailableError(f"OIDC discovery returned an invalid {name}.")
    return value


class OidcClient:
    """Async OIDC client with discovery and JWKS caching."""

    def __init__(self, settings: Settings, http_client: httpx.AsyncClient) -> None:
        issuer = settings.oidc_issuer_url
        client_id = settings.oidc_client_id
        client_secret = settings.oidc_client_secret
        redirect_uri = settings.oidc_redirect_uri
        if not issuer or not client_id or client_secret is None or not redirect_uri:
            raise ValueError("OIDC client configuration is incomplete.")
        self._issuer = issuer
        self._client_id = client_id
        self._client_secret = client_secret.get_secret_value()
        self._redirect_uri = redirect_uri
        self._scopes = settings.oidc_scopes.split()
        self._http = http_client
        self._clock_skew = settings.oidc_clock_skew_seconds
        self._cache_seconds = settings.oidc_jwks_cache_seconds
        self._allow_http = settings.app_env in {AppEnvironment.LOCAL, AppEnvironment.TEST}
        self._discovery: OidcDiscovery | None = None
        self._discovery_expires_at = 0.0
        self._jwks: dict[str, dict[str, object]] = {}
        self._jwks_expires_at = 0.0
        self._lock = asyncio.Lock()

    @property
    def redirect_uri(self) -> str:
        return self._redirect_uri

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _get_discovery(self) -> OidcDiscovery:
        now = time.monotonic()
        if self._discovery is not None and now < self._discovery_expires_at:
            return self._discovery
        async with self._lock:
            now = time.monotonic()
            if self._discovery is not None and now < self._discovery_expires_at:
                return self._discovery
            discovery_url = f"{self._issuer}/.well-known/openid-configuration"
            try:
                response = await self._http.get(
                    discovery_url, headers={"Accept": "application/json"}
                )
            except httpx.HTTPError as exc:
                raise OidcUnavailableError("OIDC discovery is unavailable.") from exc
            if response.status_code != 200:
                raise OidcUnavailableError("OIDC discovery failed.")
            try:
                raw = response.json()
            except ValueError as exc:
                raise OidcUnavailableError("OIDC discovery returned invalid JSON.") from exc
            if not isinstance(raw, dict):
                raise OidcUnavailableError("OIDC discovery returned invalid JSON.")
            payload: dict[str, object] = raw
            if payload.get("issuer") != self._issuer:
                raise OidcUnavailableError("OIDC issuer does not match configuration.")
            authorization_endpoint = _validate_endpoint(
                payload.get("authorization_endpoint"),
                "authorization_endpoint",
                allow_http=self._allow_http,
            )
            token_endpoint = _validate_endpoint(
                payload.get("token_endpoint"),
                "token_endpoint",
                allow_http=self._allow_http,
            )
            jwks_uri = _validate_endpoint(
                payload.get("jwks_uri"), "jwks_uri", allow_http=self._allow_http
            )
            end_session_raw = payload.get("end_session_endpoint")
            end_session_endpoint: str | None = None
            if end_session_raw is not None:
                end_session_endpoint = _validate_endpoint(
                    end_session_raw,
                    "end_session_endpoint",
                    allow_http=self._allow_http,
                )
            self._discovery = OidcDiscovery(
                issuer=self._issuer,
                authorization_endpoint=authorization_endpoint,
                token_endpoint=token_endpoint,
                jwks_uri=jwks_uri,
                end_session_endpoint=end_session_endpoint,
            )
            self._discovery_expires_at = time.monotonic() + self._cache_seconds
            return self._discovery

    async def authorization_url(self, *, state: str, nonce: str, code_challenge: str) -> str:
        discovery = await self._get_discovery()
        params = {
            "response_type": "code",
            "client_id": self._client_id,
            "redirect_uri": self._redirect_uri,
            "scope": " ".join(self._scopes),
            "state": state,
            "nonce": nonce,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
        }
        parts = urlsplit(discovery.authorization_endpoint)
        existing_query = parse_qsl(parts.query, keep_blank_values=True)
        query = urlencode([*existing_query, *params.items()])
        return urlunsplit((parts.scheme, parts.netloc, parts.path, query, ""))

    async def exchange_code(self, *, code: str, code_verifier: str) -> str:
        discovery = await self._get_discovery()
        data = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": self._redirect_uri,
            "code_verifier": code_verifier,
        }
        try:
            response = await self._http.post(
                discovery.token_endpoint,
                data=data,
                auth=(self._client_id, self._client_secret),
                headers={"Accept": "application/json"},
            )
        except httpx.HTTPError as exc:
            raise OidcUnavailableError("OIDC token endpoint is unavailable.") from exc
        if response.status_code >= 500 or response.status_code == 429:
            raise OidcUnavailableError("OIDC token endpoint is unavailable.")
        if response.status_code != 200:
            raise OidcLoginError("OIDC token exchange was rejected.")
        try:
            raw = response.json()
        except ValueError as exc:
            raise OidcLoginError("OIDC token response is invalid.") from exc
        if not isinstance(raw, dict):
            raise OidcLoginError("OIDC token response is invalid.")
        payload: dict[str, object] = raw
        id_token = payload.get("id_token")
        if not isinstance(id_token, str) or not id_token or len(id_token) > 32768:
            raise OidcLoginError("OIDC token response does not include an ID token.")
        return id_token

    async def _get_jwks(self, *, force: bool = False) -> dict[str, dict[str, object]]:
        now = time.monotonic()
        if not force and self._jwks and now < self._jwks_expires_at:
            return self._jwks
        discovery = await self._get_discovery()
        async with self._lock:
            now = time.monotonic()
            if not force and self._jwks and now < self._jwks_expires_at:
                return self._jwks
            try:
                response = await self._http.get(
                    discovery.jwks_uri, headers={"Accept": "application/json"}
                )
            except httpx.HTTPError as exc:
                raise OidcUnavailableError("OIDC JWKS is unavailable.") from exc
            if response.status_code != 200:
                raise OidcUnavailableError("OIDC JWKS fetch failed.")
            try:
                raw = response.json()
            except ValueError as exc:
                raise OidcUnavailableError("OIDC JWKS returned invalid JSON.") from exc
            if not isinstance(raw, dict):
                raise OidcUnavailableError("OIDC JWKS returned invalid JSON.")
            payload: dict[str, object] = raw
            keys_raw = payload.get("keys")
            if not isinstance(keys_raw, list) or not keys_raw:
                raise OidcUnavailableError("OIDC JWKS has no keys.")
            keys: dict[str, dict[str, object]] = {}
            for item in keys_raw:
                if not isinstance(item, dict):
                    raise OidcUnavailableError("OIDC JWKS contains an invalid key.")
                key: dict[str, object] = item
                key_use = key.get("use")
                if key_use is not None and key_use != "sig":
                    continue
                kid = key.get("kid")
                if not isinstance(kid, str) or not kid:
                    continue
                if kid in keys:
                    raise OidcUnavailableError("OIDC JWKS contains duplicate key IDs.")
                keys[kid] = key
            if not keys:
                raise OidcUnavailableError("OIDC JWKS has no usable signing keys.")
            self._jwks = keys
            self._jwks_expires_at = time.monotonic() + self._cache_seconds
            return keys

    async def _signing_key(self, kid: str, alg: str) -> dict[str, object]:
        jwks = await self._get_jwks()
        key = jwks.get(kid)
        if key is None:
            jwks = await self._get_jwks(force=True)
            key = jwks.get(kid)
        if key is None:
            raise OidcLoginError("ID token signing key is unknown.")
        key_alg = key.get("alg")
        if key_alg is not None and key_alg != alg:
            raise OidcLoginError("ID token algorithm does not match its signing key.")
        return key

    async def validate_id_token(self, id_token: str, *, expected_nonce: str) -> OidcIdentity:
        if not id_token or len(id_token) > 32768:
            raise OidcLoginError("ID token is missing.")
        try:
            header = jwt.get_unverified_header(id_token)
        except jwt.PyJWTError as exc:
            raise OidcLoginError("ID token header is invalid.") from exc
        alg = header.get("alg")
        if not isinstance(alg, str) or alg not in ALLOWED_SIGNING_ALGORITHMS:
            raise OidcLoginError("ID token algorithm is not allowed.")
        kid = header.get("kid")
        if not isinstance(kid, str) or not kid or len(kid) > 200:
            raise OidcLoginError("ID token key ID is missing.")

        key_data = await self._signing_key(kid, alg)
        try:
            jwk = jwt.PyJWK.from_dict(key_data, algorithm=alg)
        except jwt.PyJWTError as exc:
            raise OidcLoginError("ID token signing key is invalid.") from exc
        try:
            claims = jwt.decode(
                id_token,
                key=jwk.key,
                algorithms=[alg],
                audience=self._client_id,
                issuer=self._issuer,
                leeway=self._clock_skew,
                options={
                    "require": ["iss", "sub", "aud", "exp", "iat", "nonce"],
                    "verify_signature": True,
                    "verify_exp": True,
                    "verify_iat": True,
                    "verify_nbf": True,
                    "verify_aud": True,
                    "verify_iss": True,
                },
            )
        except jwt.PyJWTError as exc:
            raise OidcLoginError("ID token validation failed.") from exc
        if not isinstance(claims, dict):
            raise OidcLoginError("ID token payload is invalid.")
        payload: dict[str, object] = claims

        azp = payload.get("azp")
        if azp is not None and azp != self._client_id:
            raise OidcLoginError("ID token authorized party is invalid.")
        aud = payload.get("aud")
        if isinstance(aud, list) and len(aud) > 1 and azp != self._client_id:
            raise OidcLoginError("ID token authorized party is required.")
        nonce = payload.get("nonce")
        if not isinstance(nonce, str) or not hmac.compare_digest(nonce, expected_nonce):
            raise OidcLoginError("ID token nonce is invalid.")
        iat = payload.get("iat")
        if (
            not isinstance(iat, (int, float))
            or isinstance(iat, bool)
            or iat > time.time() + self._clock_skew
        ):
            raise OidcLoginError("ID token issue time is invalid.")
        sub = payload.get("sub")
        if (
            not isinstance(sub, str)
            or not sub
            or len(sub) > 255
            or any(ord(character) < 32 or ord(character) == 127 for character in sub)
        ):
            raise OidcLoginError("ID token subject is invalid.")

        raw_email = payload.get("email")
        email: str | None = None
        if raw_email is not None:
            if not isinstance(raw_email, str):
                raise OidcLoginError("ID token email is invalid.")
            normalized_email = raw_email.strip().lower()
            if (
                not normalized_email
                or len(normalized_email) > 320
                or "@" not in normalized_email
                or any(
                    character.isspace() or ord(character) < 32 or ord(character) == 127
                    for character in normalized_email
                )
            ):
                raise OidcLoginError("ID token email is invalid.")
            email = normalized_email

        raw_email_verified = payload.get("email_verified")
        if raw_email_verified is None:
            email_verified = False
        elif isinstance(raw_email_verified, bool):
            email_verified = raw_email_verified
        else:
            raise OidcLoginError("ID token email verification claim is invalid.")

        display_name: str | None = None
        raw_name = payload.get("name")
        if isinstance(raw_name, str):
            candidate = raw_name.strip()
            if (
                candidate
                and len(candidate) <= 200
                and not any(ord(character) < 32 or ord(character) == 127 for character in candidate)
            ):
                display_name = candidate

        return OidcIdentity(
            subject=sub,
            email=email,
            email_verified=email_verified,
            display_name=display_name,
        )
