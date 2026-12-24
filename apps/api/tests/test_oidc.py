import base64
import json
from collections.abc import AsyncIterator
from dataclasses import dataclass

import httpx
import jwt
import pytest

from app.core.config import AppEnvironment, AuthMode, Settings
from app.modules.identity.oidc import (
    OidcClient,
    OidcLoginError,
    OidcUnavailableError,
    generate_pkce_pair,
)
from tests.oidc_fake import FakeOidcProvider, FakeSigningKey


def oidc_settings() -> Settings:
    return Settings(
        _env_file=None,
        app_env=AppEnvironment.TEST,
        auth_mode=AuthMode.OIDC,
        oidc_issuer_url="https://idp.example.test",
        oidc_client_id="grc-nexus-test-client",
        oidc_client_secret="synthetic-test-client-secret",
        oidc_redirect_uri="http://testserver/api/v1/auth/callback",
    )


@dataclass
class OidcClientContext:
    settings: Settings
    provider: FakeOidcProvider
    client: OidcClient


@pytest.fixture
async def oidc_client_context() -> AsyncIterator[OidcClientContext]:
    settings = oidc_settings()
    provider = FakeOidcProvider()
    http_client = httpx.AsyncClient(transport=httpx.MockTransport(provider.handle))
    client = OidcClient(settings, http_client)
    try:
        yield OidcClientContext(settings=settings, provider=provider, client=client)
    finally:
        await client.aclose()


def _unsigned_alg_none_token(claims: dict[str, object]) -> str:
    def encode(value: dict[str, object]) -> str:
        raw = json.dumps(value, separators=(",", ":")).encode("utf-8")
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")

    header = {"alg": "none", "typ": "JWT", "kid": "key-1"}
    return f"{encode(header)}.{encode(claims)}."


def test_pkce_pair_uses_s256_challenge() -> None:
    verifier, challenge = generate_pkce_pair()

    assert 43 <= len(verifier) <= 128
    import hashlib

    expected = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest())
        .rstrip(b"=")
        .decode("ascii")
    )
    assert challenge == expected


@pytest.mark.asyncio
async def test_authorization_url_and_valid_token_exchange(
    oidc_client_context: OidcClientContext,
) -> None:
    provider = oidc_client_context.provider
    client = oidc_client_context.client
    verifier, challenge = generate_pkce_pair()

    url = await client.authorization_url(state="state-1", nonce="nonce-1", code_challenge=challenge)

    assert url.startswith(provider.authorization_endpoint)
    assert "response_type=code" in url
    assert "code_challenge_method=S256" in url
    assert "openid" in url
    code, state = provider.authorize(url)
    assert state == "state-1"
    id_token = await client.exchange_code(code=code, code_verifier=verifier)

    identity = await client.validate_id_token(id_token, expected_nonce="nonce-1")
    assert identity.subject == "dev-acme-admin"
    assert identity.email is None
    assert identity.email_verified is False
    assert identity.display_name is None


@pytest.mark.asyncio
async def test_discovery_rejects_issuer_mismatch(
    oidc_client_context: OidcClientContext,
) -> None:
    oidc_client_context.provider.discovery_issuer = "https://other-idp.example.test"

    with pytest.raises(OidcUnavailableError, match="issuer"):
        await oidc_client_context.client.authorization_url(
            state="state-1", nonce="nonce-1", code_challenge="challenge"
        )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("claims_override", "remove_claims"),
    [
        ({"iss": "https://wrong-issuer.example.test"}, None),
        ({"aud": "other-client"}, None),
        ({"azp": "other-client"}, None),
        ({"exp": 1}, None),
        ({"iat": 4102444800}, None),
        ({"nonce": "wrong-nonce"}, None),
        ({"sub": ""}, None),
        (None, {"nonce"}),
        (None, {"sub"}),
        (None, {"exp"}),
    ],
)
async def test_invalid_id_token_claims_are_rejected(
    oidc_client_context: OidcClientContext,
    claims_override: dict[str, object] | None,
    remove_claims: set[str] | None,
) -> None:
    provider = oidc_client_context.provider
    token = provider.mint_id_token(
        subject="dev-acme-admin",
        nonce="nonce-1",
        claims_override=claims_override,
        remove_claims=remove_claims,
    )

    with pytest.raises(OidcLoginError):
        await oidc_client_context.client.validate_id_token(token, expected_nonce="nonce-1")


@pytest.mark.asyncio
async def test_id_token_with_wrong_nonce_expectation_is_rejected(
    oidc_client_context: OidcClientContext,
) -> None:
    provider = oidc_client_context.provider
    token = provider.mint_id_token(subject="dev-acme-admin", nonce="nonce-1")

    with pytest.raises(OidcLoginError, match="nonce"):
        await oidc_client_context.client.validate_id_token(token, expected_nonce="nonce-2")


@pytest.mark.asyncio
async def test_id_token_with_bad_signature_is_rejected(
    oidc_client_context: OidcClientContext,
) -> None:
    provider = oidc_client_context.provider
    provider.signature_key = FakeSigningKey.generate("attacker-key")
    token = provider.mint_id_token(subject="dev-acme-admin", nonce="nonce-1")

    with pytest.raises(OidcLoginError):
        await oidc_client_context.client.validate_id_token(token, expected_nonce="nonce-1")


@pytest.mark.asyncio
@pytest.mark.parametrize("alg", ["HS256", "none"])
async def test_id_token_with_disallowed_algorithm_is_rejected(
    oidc_client_context: OidcClientContext, alg: str
) -> None:
    provider = oidc_client_context.provider
    claims = {
        "iss": provider.issuer,
        "sub": "dev-acme-admin",
        "aud": provider.client_id,
        "iat": 1,
        "exp": 2,
        "nonce": "nonce-1",
    }
    if alg == "none":
        token = _unsigned_alg_none_token(claims)
    else:
        token = jwt.encode(
            claims,
            "synthetic-shared-secret-that-is-long-enough-for-hs256",
            algorithm="HS256",
            headers={"kid": "key-1"},
        )

    with pytest.raises(OidcLoginError, match="algorithm"):
        await oidc_client_context.client.validate_id_token(token, expected_nonce="nonce-1")


@pytest.mark.asyncio
async def test_id_token_without_key_id_or_unknown_key_is_rejected(
    oidc_client_context: OidcClientContext,
) -> None:
    provider = oidc_client_context.provider
    claims = {
        "iss": provider.issuer,
        "sub": "dev-acme-admin",
        "aud": provider.client_id,
        "iat": int(__import__("time").time()),
        "exp": int(__import__("time").time()) + 300,
        "nonce": "nonce-1",
    }
    no_kid = jwt.encode(claims, provider.signing_key.private_key, algorithm="RS256")
    with pytest.raises(OidcLoginError, match="key ID"):
        await oidc_client_context.client.validate_id_token(no_kid, expected_nonce="nonce-1")

    unknown_kid = jwt.encode(
        claims,
        provider.signing_key.private_key,
        algorithm="RS256",
        headers={"kid": "unknown-kid"},
    )
    with pytest.raises(OidcLoginError, match="signing key"):
        await oidc_client_context.client.validate_id_token(unknown_kid, expected_nonce="nonce-1")


@pytest.mark.asyncio
async def test_jwks_is_refreshed_when_a_new_key_id_appears(
    oidc_client_context: OidcClientContext,
) -> None:
    provider = oidc_client_context.provider
    client = oidc_client_context.client
    first = provider.mint_id_token(subject="dev-acme-admin", nonce="nonce-1")
    assert (await client.validate_id_token(first, expected_nonce="nonce-1")).subject == (
        "dev-acme-admin"
    )

    provider.rotate("key-2")
    rotated = provider.mint_id_token(subject="dev-acme-admin", nonce="nonce-1")

    assert (await client.validate_id_token(rotated, expected_nonce="nonce-1")).subject == (
        "dev-acme-admin"
    )


@pytest.mark.asyncio
async def test_valid_identity_claims_are_returned(oidc_client_context: OidcClientContext) -> None:
    provider = oidc_client_context.provider
    token = provider.mint_id_token(
        subject="invitee-subject",
        nonce="nonce-1",
        claims_override={
            "email": " New.Person@Example.Test ",
            "email_verified": True,
            "name": " New Person ",
        },
    )

    identity = await oidc_client_context.client.validate_id_token(token, expected_nonce="nonce-1")

    assert identity.subject == "invitee-subject"
    assert identity.email == "new.person@example.test"
    assert identity.email_verified is True
    assert identity.display_name == "New Person"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "claims_override",
    [
        {"email": 123},
        {"email": "not-an-email"},
        {"email": "person@example.test", "email_verified": "true"},
    ],
)
async def test_invalid_identity_claims_are_rejected(
    oidc_client_context: OidcClientContext, claims_override: dict[str, object]
) -> None:
    token = oidc_client_context.provider.mint_id_token(
        subject="invitee-subject", nonce="nonce-1", claims_override=claims_override
    )

    with pytest.raises(OidcLoginError):
        await oidc_client_context.client.validate_id_token(token, expected_nonce="nonce-1")


@pytest.mark.asyncio
async def test_token_exchange_errors_are_classified(
    oidc_client_context: OidcClientContext,
) -> None:
    provider = oidc_client_context.provider
    client = oidc_client_context.client
    verifier, challenge = generate_pkce_pair()
    url = await client.authorization_url(state="state-1", nonce="nonce-1", code_challenge=challenge)
    code, _ = provider.authorize(url)

    provider.token_status = 400
    with pytest.raises(OidcLoginError):
        await client.exchange_code(code=code, code_verifier=verifier)

    provider.token_status = 503
    with pytest.raises(OidcUnavailableError):
        await client.exchange_code(code=code, code_verifier=verifier)

    provider.token_status = 200
    provider.fail_requests = True
    with pytest.raises(OidcUnavailableError):
        await client.exchange_code(code=code, code_verifier=verifier)

    provider.fail_requests = False
    provider.token_body_override = {"token_type": "Bearer"}
    with pytest.raises(OidcLoginError):
        await client.exchange_code(code=code, code_verifier=verifier)


def test_oidc_client_rejects_incomplete_configuration() -> None:
    settings = Settings(
        _env_file=None,
        app_env=AppEnvironment.TEST,
        auth_mode=AuthMode.DISABLED,
    )
    with pytest.raises(ValueError, match="incomplete"):
        OidcClient(settings, httpx.AsyncClient())
