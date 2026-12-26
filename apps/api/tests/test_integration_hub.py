"""Unit tests for the Integration Hub catalog, secret box and connector runtimes."""

import base64
import re
import secrets
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError

from app.core.config import AppEnvironment, Settings
from app.core.secret_box import (
    EncryptedSecret,
    SecretBoxError,
    decrypt_secret,
    encrypt_secret,
    load_keyring,
    tenant_aad,
)
from app.modules.integrations import connectors
from app.modules.integrations.catalog import (
    CONNECTOR_COUNT,
    CONNECTORS,
    ConnectorAuthType,
    ConnectorCategory,
    ConnectorConfigError,
    ConnectorImplementation,
    get_connector,
    validate_config,
    validate_credentials,
)
from app.modules.integrations.connectors import (
    ConnectorBlockedError,
    ConnectorRequestError,
    RestResponse,
    RestTarget,
)
from app.modules.integrations.schemas import IntegrationCreate, IntegrationUpdate

DATABASE_URL = "postgresql+asyncpg://grc_nexus:test_only_not_a_secret@db.test:5432/grc_nexus"


def make_key() -> str:
    return base64.b64encode(secrets.token_bytes(32)).decode()


def make_settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "_env_file": None,
        "app_env": AppEnvironment.TEST,
        "database_url": DATABASE_URL,
        "integration_allowed_hosts": "api.example.test, data.example.test",
    }
    values.update(overrides)
    return Settings(**values)  # type: ignore[arg-type]


def test_connector_count_and_documented_counts_match_catalog() -> None:
    from app.seed import INTEGRATION_CATALOG_SIZE

    assert CONNECTOR_COUNT == len(CONNECTORS) == INTEGRATION_CATALOG_SIZE
    repo_root = Path(__file__).resolve().parents[3]
    doc_paths = [repo_root / "README.md", *sorted((repo_root / "docs").glob("*.md"))]
    patterns = (
        re.compile(r"(\d+)-connector catalog"),
        re.compile(r"catalog has (\d+) connectors"),
    )
    matches = 0
    for path in doc_paths:
        text = path.read_text(encoding="utf-8")
        for pattern in patterns:
            for match in pattern.finditer(text):
                matches += 1
                assert int(match.group(1)) == CONNECTOR_COUNT, (
                    f"{path.name} states {match.group(0)!r} but the catalog has "
                    f"{CONNECTOR_COUNT} connectors"
                )
    assert matches >= 4


def test_catalog_has_unique_keys_required_categories_and_honest_modes() -> None:
    keys = [connector.key for connector in CONNECTORS]
    assert len(keys) == len(set(keys))
    assert {
        "entra-id",
        "active-directory",
        "okta",
        "google-workspace",
        "microsoft-graph",
        "intune",
        "defender",
        "sentinel",
        "purview",
        "microsoft-365",
        "azure-arm",
        "aws-security-hub",
        "aws-iam",
        "aws-cloudtrail",
        "azure",
        "gcp",
        "jira",
        "servicenow",
        "azure-devops",
        "github",
        "gitlab",
        "tenable",
        "qualys",
        "rapid7",
        "crowdstrike",
        "sophos",
        "virustotal",
        "hris-generic",
        "slack",
        "microsoft-teams",
        "have-i-been-pwned",
        "enisa-resources",
        "security-advisories",
        "generic-rest",
        "webhook",
    } <= set(keys)
    rest = get_connector("generic-rest")
    assert rest.implementation is ConnectorImplementation.REST
    assert rest.simulated is False
    for connector in CONNECTORS:
        if connector.key != "generic-rest":
            assert connector.simulated is True
            assert connector.simulated_entity
            assert connector.simulated_record_count >= 0
    assert get_connector("entra-id").auth_type is ConnectorAuthType.OAUTH2
    assert get_connector("entra-id").scopes
    assert get_connector("entra-id").category is ConnectorCategory.IDENTITY
    with pytest.raises(ConnectorConfigError, match="Unknown connector"):
        get_connector("does-not-exist")


def test_rest_config_requires_https_and_safe_path_and_credentials_use_one_method() -> None:
    rest = get_connector("generic-rest")
    with pytest.raises(ConnectorConfigError, match="Base URL is required"):
        validate_config(rest, {})
    for bad_url in (
        "http://api.example.test",
        "https://user:pass@api.example.test",
        "https://api.example.test/path?x=1",
        "https://api.example.test/#frag",
        "https://api.example.test/../other",
        "https://api.example.test:0",
        "https://api.example.test:99999",
    ):
        with pytest.raises(ConnectorConfigError):
            validate_config(rest, {"base_url": bad_url})
    cleaned = validate_config(
        rest, {"base_url": "https://api.example.test/", "path": "/v1/records"}
    )
    assert cleaned == {"base_url": "https://api.example.test", "path": "/v1/records"}
    with pytest.raises(ConnectorConfigError, match="Unknown config"):
        validate_config(rest, {"base_url": "https://api.example.test", "path": "/v1", "extra": "x"})
    with pytest.raises(ConnectorConfigError, match="Resource path"):
        validate_config(rest, {"base_url": "https://api.example.test", "path": "no-slash"})
    with pytest.raises(ConnectorConfigError, match="Unknown credential"):
        validate_credentials(rest, {"password": "x"})
    with pytest.raises(ConnectorConfigError, match="only one REST authentication"):
        validate_credentials(rest, {"bearer_token": "a", "api_key": "b"})
    with pytest.raises(ConnectorConfigError, match="Basic authentication requires both"):
        validate_credentials(rest, {"basic_username": "a"})
    assert validate_credentials(rest, {"bearer_token": " synthetic-token "}) == {
        "bearer_token": "synthetic-token"
    }


def test_simulated_connector_accepts_empty_credentials_and_requires_complete_oauth_pair() -> None:
    entra = get_connector("entra-id")
    assert validate_credentials(entra, {}) == {}
    with pytest.raises(ConnectorConfigError, match="Client secret is required"):
        validate_credentials(entra, {"client_id": "synthetic-client"})
    with pytest.raises(ConnectorConfigError, match="https URL"):
        validate_config(entra, {"instance_url": "http://synthetic.example.test"})
    assert validate_config(entra, {"instance_url": "https://synthetic.example.test/"}) == {
        "instance_url": "https://synthetic.example.test/"
    }


def test_secret_box_round_trip_is_tenant_bound_and_tamper_evident() -> None:
    key = make_key()
    tenant_a = "11111111-1111-4111-8111-111111111111"
    tenant_b = "22222222-2222-4222-8222-222222222222"
    encrypted = encrypt_secret('{"api_key":"synthetic"}', key, aad=tenant_aad(tenant_a))
    assert b"synthetic" not in encrypted.ciphertext
    assert decrypt_secret(encrypted, key, aad=tenant_aad(tenant_a)) == '{"api_key":"synthetic"}'
    with pytest.raises(SecretBoxError):
        decrypt_secret(encrypted, key, aad=tenant_aad(tenant_b))
    tampered = bytearray(encrypted.ciphertext)
    tampered[0] ^= 0x01
    with pytest.raises(SecretBoxError):
        decrypt_secret(
            EncryptedSecret(nonce=encrypted.nonce, ciphertext=bytes(tampered)),
            key,
            aad=tenant_aad(tenant_a),
        )
    with pytest.raises(SecretBoxError):
        decrypt_secret(encrypted, make_key(), aad=tenant_aad(tenant_a))
    with pytest.raises(SecretBoxError):
        encrypt_secret("x", "not-base64!")


def test_keyring_supports_legacy_key_and_rotation_entries() -> None:
    legacy = make_key()
    keys, active = load_keyring(None, legacy, "v1")
    assert active == "v1"
    assert keys == {"v1": legacy}
    assert load_keyring(f"v1:{legacy}, v2:{make_key()}", legacy, "v2")[1] == "v2"
    with pytest.raises(SecretBoxError, match="duplicate"):
        load_keyring(f"v1:{legacy},v1:{legacy}", None, "v1")
    with pytest.raises(SecretBoxError, match="active"):
        load_keyring(f"v1:{legacy}", None, "v2")
    with pytest.raises(SecretBoxError, match="id:base64key"):
        load_keyring("not-a-keyring", None, "v1")
    with pytest.raises(ValidationError, match="INTEGRATION_ENCRYPTION_KEYS"):
        make_settings(
            integration_encryption_keys=f"v1:{legacy}",
            integration_active_key_id="missing",
        )


def test_settings_reject_invalid_encryption_key_and_allowed_hosts() -> None:
    with pytest.raises(ValidationError, match="INTEGRATION_ENCRYPTION_KEY"):
        make_settings(integration_encryption_key="too-short")
    for invalid_hosts in (
        "https://api.example.test",
        "-bad.example.test",
        "bad-.example.test",
        "127.0.0.1",
        "localhost",
    ):
        with pytest.raises(ValidationError, match="INTEGRATION_ALLOWED_HOSTS"):
            make_settings(integration_allowed_hosts=invalid_hosts)
    settings = make_settings(integration_encryption_key=make_key())
    assert settings.integration_allowed_host_set == {"api.example.test", "data.example.test"}
    assert make_settings().integration_encryption_key is None


@pytest.mark.asyncio
async def test_allowed_target_enforces_allowlist_https_and_public_dns(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = make_settings()

    async def public_hosts(host: str, port: int) -> list[str]:
        assert host == "api.example.test"
        assert port == 443
        return ["93.184.216.34"]

    monkeypatch.setattr(connectors, "_resolve_hosts", public_hosts)
    target = await connectors.ensure_allowed_rest_target(
        {"base_url": "https://api.example.test", "path": "/v1/records"}, settings
    )
    assert target.url == "https://api.example.test/v1/records"
    assert target.connect_url == "https://93.184.216.34:443/v1/records"
    assert target.host == target.host_header == "api.example.test"
    assert target.address == "93.184.216.34"

    with pytest.raises(ConnectorBlockedError, match="INTEGRATION_ALLOWED_HOSTS"):
        await connectors.ensure_allowed_rest_target(
            {"base_url": "https://blocked.example.test"}, settings
        )

    async def private_hosts(host: str, port: int) -> list[str]:
        del host, port
        return ["10.0.0.5"]

    monkeypatch.setattr(connectors, "_resolve_hosts", private_hosts)
    with pytest.raises(ConnectorBlockedError, match="non-public"):
        await connectors.ensure_allowed_rest_target(
            {"base_url": "https://api.example.test"}, settings
        )

    async def mixed_hosts(host: str, port: int) -> list[str]:
        del host, port
        return ["93.184.216.34", "127.0.0.1"]

    monkeypatch.setattr(connectors, "_resolve_hosts", mixed_hosts)
    with pytest.raises(ConnectorBlockedError, match="non-public"):
        await connectors.ensure_allowed_rest_target(
            {"base_url": "https://api.example.test"}, settings
        )

    async def nat64_hosts(host: str, port: int) -> list[str]:
        del host, port
        return ["64:ff9b::7f00:1"]

    monkeypatch.setattr(connectors, "_resolve_hosts", nat64_hosts)
    with pytest.raises(ConnectorBlockedError, match="non-public"):
        await connectors.ensure_allowed_rest_target(
            {"base_url": "https://api.example.test"}, settings
        )

    async def mapped_hosts(host: str, port: int) -> list[str]:
        del host, port
        return ["::ffff:127.0.0.1"]

    monkeypatch.setattr(connectors, "_resolve_hosts", mapped_hosts)
    with pytest.raises(ConnectorBlockedError, match="non-public"):
        await connectors.ensure_allowed_rest_target(
            {"base_url": "https://api.example.test"}, settings
        )

    async def unresolved(host: str, port: int) -> list[str]:
        del host, port
        raise OSError("dns failure")

    monkeypatch.setattr(connectors, "_resolve_hosts", unresolved)
    with pytest.raises(ConnectorRequestError, match="could not be resolved"):
        await connectors.ensure_allowed_rest_target(
            {"base_url": "https://api.example.test"}, settings
        )

    with pytest.raises(ConnectorBlockedError, match="https"):
        await connectors.ensure_allowed_rest_target(
            {"base_url": "http://api.example.test"}, settings
        )

    monkeypatch.setattr(connectors, "_resolve_hosts", public_hosts)
    for bad_path in ("/../other", "/%2e%2e/other", "/bad path", "no-slash"):
        with pytest.raises(ConnectorBlockedError, match="path"):
            await connectors.ensure_allowed_rest_target(
                {"base_url": "https://api.example.test", "path": bad_path}, settings
            )
    with pytest.raises(ConnectorBlockedError, match="path"):
        await connectors.ensure_allowed_rest_target(
            {"base_url": "https://api.example.test", "path": "/v1?x=1"}, settings
        )

    for bad_port_target in ("https://api.example.test:0", "https://api.example.test:99999"):
        with pytest.raises(ConnectorBlockedError, match="valid https port"):
            await connectors.ensure_allowed_rest_target({"base_url": bad_port_target}, settings)


@pytest.mark.asyncio
async def test_allowed_target_pins_ipv6_with_host_header(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = make_settings()

    async def public_ipv6(host: str, port: int) -> list[str]:
        assert host == "data.example.test"
        assert port == 8443
        return ["2606:4700:4700::1111"]

    monkeypatch.setattr(connectors, "_resolve_hosts", public_ipv6)
    target = await connectors.ensure_allowed_rest_target(
        {"base_url": "https://data.example.test:8443", "path": "/v1"}, settings
    )
    assert target.url == "https://data.example.test:8443/v1"
    assert target.connect_url == "https://[2606:4700:4700::1111]:8443/v1"
    assert target.host_header == "data.example.test:8443"
    assert target.address == "2606:4700:4700::1111"


def _target(
    path: str = "/",
    *,
    ip: str = "93.184.216.34",
    host: str = "api.example.test",
    port: int = 443,
) -> RestTarget:
    literal = f"[{ip}]" if ":" in ip else ip
    return RestTarget(
        url=f"https://{host}{path}",
        connect_url=f"https://{literal}:{port}{path}",
        host=host,
        host_header=host if port == 443 else f"{host}:{port}",
        address=ip,
    )


@pytest.mark.asyncio
async def test_rest_request_sends_auth_parses_json_and_enforces_size_limit() -> None:
    settings = make_settings(integration_max_response_bytes=1024)
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"items": [{"id": "synthetic-1"}, {"id": "synthetic-2"}]})

    transport = httpx.MockTransport(handler)
    response = await connectors.perform_rest_request(
        _target("/v1/records"),
        {"bearer_token": "synthetic-bearer-value"},
        settings,
        transport=transport,
    )
    assert response.status_code == 200
    assert response.json_body == {"items": [{"id": "synthetic-1"}, {"id": "synthetic-2"}]}
    assert seen[0].headers["authorization"] == "Bearer synthetic-bearer-value"
    assert seen[0].headers["accept"] == "application/json"
    assert seen[0].url.host == "93.184.216.34"
    assert seen[0].headers["host"] == "api.example.test"
    assert seen[0].extensions.get("sni_hostname") == "api.example.test"

    def api_key_handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["x-api-key"] == "synthetic-api-key"
        assert "authorization" not in request.headers
        return httpx.Response(200, json=[])

    await connectors.perform_rest_request(
        _target(),
        {"api_key": "synthetic-api-key"},
        settings,
        transport=httpx.MockTransport(api_key_handler),
    )

    def huge_handler(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(200, content=b"x" * (2048))

    with pytest.raises(ConnectorRequestError, match="exceeded the allowed size"):
        await connectors.perform_rest_request(
            _target(),
            {},
            settings,
            transport=httpx.MockTransport(huge_handler),
        )

    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    with pytest.raises(ConnectorRequestError, match="timed out"):
        await connectors.perform_rest_request(
            _target(),
            {},
            settings,
            transport=httpx.MockTransport(timeout_handler),
        )


@pytest.mark.asyncio
async def test_rest_outcomes_and_simulation_outcomes_are_truthful() -> None:
    settings = make_settings()

    def list_handler(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(200, json=[{"id": 1}, {"id": 2}, {"id": 3}])

    passed = await connectors.run_rest_test(
        _target(),
        {},
        settings,
        transport=httpx.MockTransport(list_handler),
    )
    assert passed.mode == "live"
    assert passed.outcome == "passed"
    assert passed.verified is True
    assert passed.http_status == 200

    sync_outcome = await connectors.run_rest_sync(
        _target(),
        {},
        settings,
        transport=httpx.MockTransport(list_handler),
    )
    assert sync_outcome.mode == "live"
    assert sync_outcome.status == "completed"
    assert sync_outcome.records_fetched == 3
    assert sync_outcome.summary["record_count"] == 3
    assert sync_outcome.summary["top_level_keys"] == []
    assert isinstance(sync_outcome.summary["response_bytes"], int)
    assert sync_outcome.summary["response_bytes"] > 0

    def wrapped_handler(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(200, json={"items": [{"id": 1}, {"id": 2}], "next": None})

    wrapped = await connectors.run_rest_sync(
        _target(),
        {},
        settings,
        transport=httpx.MockTransport(wrapped_handler),
    )
    assert wrapped.records_fetched == 2
    assert wrapped.summary["list_key"] == "items"

    def error_handler(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(503, json={"error": "synthetic"})

    failed_test = await connectors.run_rest_test(
        _target(),
        {},
        settings,
        transport=httpx.MockTransport(error_handler),
    )
    assert failed_test.outcome == "failed"
    assert failed_test.verified is False
    assert failed_test.http_status == 503
    failed_sync = await connectors.run_rest_sync(
        _target(),
        {},
        settings,
        transport=httpx.MockTransport(error_handler),
    )
    assert failed_sync.status == "failed"
    assert failed_sync.error_message == "The integration returned HTTP 503."

    def text_handler(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(200, text="not json")

    invalid_sync = await connectors.run_rest_sync(
        _target(),
        {},
        settings,
        transport=httpx.MockTransport(text_handler),
    )
    assert invalid_sync.status == "failed"
    assert invalid_sync.error_message == "The integration response was not valid JSON."

    entra = get_connector("entra-id")
    simulated_test = connectors.run_simulated_test(entra)
    assert simulated_test.mode == "simulated"
    assert simulated_test.outcome == "simulated"
    assert simulated_test.verified is False
    assert "Simulation only" in simulated_test.message
    simulated_sync = connectors.run_simulated_sync(entra)
    assert simulated_sync.mode == "simulated"
    assert simulated_sync.status == "completed"
    assert simulated_sync.records_fetched == entra.simulated_record_count
    assert simulated_sync.summary["simulated"] is True
    assert "No external service was contacted" in str(simulated_sync.summary["note"])


def test_rest_response_dataclass_exposes_no_credentials() -> None:
    response = RestResponse(status_code=200, json_body={}, byte_count=2, content_type="text")
    assert "synthetic-bearer-value" not in repr(response)


def test_rest_credentials_validate_oauth_client_credentials() -> None:
    rest = get_connector("generic-rest")
    oauth = {
        "oauth_client_id": "synthetic-client",
        "oauth_client_secret": "synthetic-secret",
        "oauth_token_url": "https://auth.example.test/oauth2/token",
        "oauth_scope": "records.read",
    }
    assert validate_credentials(rest, oauth) == oauth
    with pytest.raises(ConnectorConfigError, match="OAuth client credentials require"):
        validate_credentials(rest, {"oauth_client_id": "synthetic-client"})
    with pytest.raises(ConnectorConfigError, match="only one REST authentication"):
        validate_credentials(
            rest,
            {**oauth, "bearer_token": "synthetic-token"},
        )
    with pytest.raises(ConnectorConfigError, match="OAuth token URL"):
        validate_credentials(
            rest,
            {**oauth, "oauth_token_url": "http://auth.example.test/oauth2/token"},
        )
    with pytest.raises(ConnectorConfigError, match="OAuth scope requires"):
        validate_credentials(rest, {"oauth_scope": "records.read"})


def test_rest_oauth_authorization_url_validation_and_internal_token_fields() -> None:
    rest = get_connector("generic-rest")
    oauth = {
        "oauth_client_id": "synthetic-client",
        "oauth_client_secret": "synthetic-secret",
        "oauth_token_url": "https://auth.example.test/oauth2/token",
        "oauth_authorization_url": "https://auth.example.test/oauth2/authorize",
        "oauth_scope": "records.read",
    }
    assert validate_credentials(rest, oauth) == oauth
    with pytest.raises(ConnectorConfigError, match="OAuth client credentials require"):
        validate_credentials(rest, {"oauth_authorization_url": oauth["oauth_authorization_url"]})
    with pytest.raises(ConnectorConfigError, match="OAuth client credentials require"):
        validate_credentials(
            rest,
            {
                "oauth_client_id": "synthetic-client",
                "oauth_client_secret": "synthetic-secret",
                "oauth_authorization_url": oauth["oauth_authorization_url"],
            },
        )
    for bad_url in (
        "http://auth.example.test/oauth2/authorize",
        "https://user:pass@auth.example.test/oauth2/authorize",
        "https://auth.example.test/oauth2/authorize?x=1",
        "https://auth.example.test/oauth2/authorize#frag",
    ):
        with pytest.raises(ConnectorConfigError, match="OAuth authorization URL"):
            validate_credentials(rest, {**oauth, "oauth_authorization_url": bad_url})
    for internal_key in ("oauth_access_token", "oauth_refresh_token", "oauth_expires_at"):
        with pytest.raises(ConnectorConfigError, match="Unknown credential field"):
            validate_credentials(rest, {**oauth, internal_key: "synthetic"})


@pytest.mark.asyncio
async def test_rest_oauth_authorization_code_exchange_and_refresh(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = make_settings(
        integration_allowed_hosts="api.example.test, auth.example.test",
        integration_rate_limit_per_minute=0,
    )

    async def public_hosts(host: str, port: int) -> list[str]:
        del port
        assert host == "auth.example.test"
        return ["93.184.216.34"]

    monkeypatch.setattr(connectors, "_resolve_hosts", public_hosts)
    bodies: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = request.content.decode("ascii")
        bodies.append(body)
        if "grant_type=authorization_code" in body:
            assert "code=synthetic-code" in body
            assert "code_verifier=synthetic-verifier" in body
            assert "redirect_uri=https%3A%2F%2Fapp.example.test%2Fcallback" in body
            return httpx.Response(
                200,
                json={
                    "access_token": "synthetic-access",
                    "refresh_token": "synthetic-refresh",
                    "expires_in": 3600,
                    "token_type": "Bearer",
                },
            )
        assert "grant_type=refresh_token" in body
        assert "refresh_token=synthetic-refresh" in body
        return httpx.Response(
            200, json={"access_token": "synthetic-access-2", "token_type": "Bearer"}
        )

    transport = httpx.MockTransport(handler)
    tokens = await connectors.exchange_authorization_code(
        token_url="https://auth.example.test/oauth2/token",
        client_id="synthetic-client",
        client_secret="synthetic-secret",
        code="synthetic-code",
        redirect_uri="https://app.example.test/callback",
        code_verifier="synthetic-verifier",
        settings=settings,
        transport=transport,
    )
    assert tokens.access_token == "synthetic-access"
    assert tokens.refresh_token == "synthetic-refresh"
    assert tokens.expires_in == 3600
    credentials = {
        "oauth_client_id": "synthetic-client",
        "oauth_client_secret": "synthetic-secret",
        "oauth_token_url": "https://auth.example.test/oauth2/token",
        "oauth_authorization_url": "https://auth.example.test/oauth2/authorize",
    }
    stored = connectors.apply_oauth_token_result(credentials, tokens)
    assert stored["oauth_access_token"] == "synthetic-access"
    assert stored["oauth_refresh_token"] == "synthetic-refresh"
    assert "oauth_expires_at" in stored
    assert connectors.oauth_access_token_valid(stored) is True
    refreshed = await connectors.refresh_oauth_token(stored, settings, transport=transport)
    assert refreshed.access_token == "synthetic-access-2"
    assert refreshed.refresh_token is None
    updated = connectors.apply_oauth_token_result(stored, refreshed, replace_refresh_token=False)
    assert updated["oauth_access_token"] == "synthetic-access-2"
    assert updated["oauth_refresh_token"] == "synthetic-refresh"
    assert "oauth_expires_at" not in updated
    assert len(bodies) == 2


@pytest.mark.asyncio
async def test_rest_url_validation_allows_query_only_for_pagination(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = make_settings(integration_allowed_hosts="api.example.test, auth.example.test")

    async def public_hosts(host: str, port: int) -> list[str]:
        del port
        assert host in {"api.example.test", "auth.example.test"}
        return ["93.184.216.34"]

    monkeypatch.setattr(connectors, "_resolve_hosts", public_hosts)
    target = await connectors.ensure_allowed_rest_url(
        "https://api.example.test/v1/records?page=2&limit=10", settings
    )
    assert target.url == "https://api.example.test/v1/records?page=2&limit=10"
    assert "page=2&limit=10" in target.connect_url
    for bad_url in (
        "http://api.example.test/v1/records?page=2",
        "https://user:pass@api.example.test/v1/records?page=2",
        "https://api.example.test/v1/records?page=2#fragment",
        "https://unlisted.example.test/v1/records?page=2",
    ):
        with pytest.raises(ConnectorBlockedError):
            await connectors.ensure_allowed_rest_url(bad_url, settings)
    with pytest.raises(ConnectorBlockedError, match="query"):
        await connectors.ensure_allowed_oauth_token_target(
            "https://auth.example.test/oauth2/token?extra=1", settings
        )


@pytest.mark.asyncio
async def test_rest_oauth_client_credentials_fetches_token_and_uses_bearer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = make_settings(
        integration_allowed_hosts="api.example.test, auth.example.test",
        integration_rate_limit_per_minute=0,
    )

    async def public_hosts(host: str, port: int) -> list[str]:
        del port
        assert host in {"api.example.test", "auth.example.test"}
        return ["93.184.216.34"]

    monkeypatch.setattr(connectors, "_resolve_hosts", public_hosts)
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        host_header = request.headers["host"]
        if host_header == "auth.example.test":
            assert request.method == "POST"
            body = request.content.decode("ascii")
            assert "grant_type=client_credentials" in body
            assert "client_id=synthetic-client" in body
            assert "client_secret=synthetic-secret" in body
            assert "scope=records.read" in body
            return httpx.Response(
                200,
                json={"access_token": "synthetic-access-token", "token_type": "Bearer"},
            )
        assert request.method == "GET"
        assert request.headers["authorization"] == "Bearer synthetic-access-token"
        return httpx.Response(200, json={"items": [{"id": "record-1", "title": "Synthetic"}]})

    credentials = {
        "oauth_client_id": "synthetic-client",
        "oauth_client_secret": "synthetic-secret",
        "oauth_token_url": "https://auth.example.test/oauth2/token",
        "oauth_scope": "records.read",
    }
    transport = httpx.MockTransport(handler)
    passed = await connectors.run_rest_test(
        _target("/v1/records"), credentials, settings, transport=transport
    )
    assert passed.outcome == "passed"
    assert passed.verified is True
    assert [request.method for request in seen] == ["POST", "GET"]

    synced = await connectors.run_rest_sync(
        _target("/v1/records"), credentials, settings, transport=transport
    )
    assert synced.status == "completed"
    assert synced.records_fetched == 1

    def denied_handler(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(401, json={"error": "invalid_client"})

    failed = await connectors.run_rest_test(
        _target("/v1/records"),
        credentials,
        settings,
        transport=httpx.MockTransport(denied_handler),
    )
    assert failed.outcome == "failed"
    assert failed.verified is False
    assert failed.message == "OAuth token request failed with HTTP 401."
    assert "synthetic-secret" not in failed.message


@pytest.mark.asyncio
async def test_rest_sync_paginates_normalizes_and_retries_rate_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = make_settings(
        integration_max_pages=5,
        integration_max_records=100,
        integration_rate_limit_per_minute=0,
        integration_max_retry_after_seconds=0,
    )

    async def public_hosts(host: str, port: int) -> list[str]:
        del port
        assert host == "api.example.test"
        return ["93.184.216.34"]

    monkeypatch.setattr(connectors, "_resolve_hosts", public_hosts)
    seen_urls: list[str] = []
    rate_limited = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal rate_limited
        seen_urls.append(str(request.url))
        if not rate_limited:
            rate_limited = True
            return httpx.Response(429, headers={"Retry-After": "30"})
        if "page=2" in str(request.url):
            return httpx.Response(
                200,
                json={"items": [{"id": "2", "name": "Second", "state": "open"}]},
            )
        return httpx.Response(
            200,
            json={
                "items": [
                    {
                        "id": 1,
                        "title": "First",
                        "status": "active",
                        "owner": "Avery",
                        "updated_at": "2026-01-01T00:00:00Z",
                        "extra": "kept",
                        "nested": {"skipped": True},
                    },
                    {"id": 2, "title": "Second"},
                ]
            },
            headers={"Link": '<https://api.example.test/v1/records?page=2>; rel="next"'},
        )

    outcome = await connectors.run_rest_sync(
        _target("/v1/records"),
        {},
        settings,
        transport=httpx.MockTransport(handler),
        connector=get_connector("generic-rest"),
    )
    assert outcome.status == "completed"
    assert outcome.records_fetched == 3
    assert len(seen_urls) == 3
    assert "page=2" in seen_urls[2]
    assert outcome.summary["pages_fetched"] == 2
    assert outcome.summary["truncated"] is False
    assert outcome.summary["normalized_count"] == 3
    assert outcome.summary["normalized_fields"] == [
        "attributes",
        "external_id",
        "owner",
        "status",
        "title",
        "updated_at",
    ]
    assert outcome.summary["normalization_version"] == connectors.NORMALIZATION_VERSION


@pytest.mark.asyncio
async def test_rest_sync_truncates_and_rejects_unsafe_pagination_links(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = make_settings(
        integration_max_records=1,
        integration_rate_limit_per_minute=0,
        integration_max_retry_after_seconds=0,
    )

    async def public_hosts(host: str, port: int) -> list[str]:
        del port
        assert host == "api.example.test"
        return ["93.184.216.34"]

    monkeypatch.setattr(connectors, "_resolve_hosts", public_hosts)

    def truncating_handler(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(
            200,
            json={
                "items": [{"id": 1}, {"id": 2}],
                "next": "https://api.example.test/v1/records?page=2",
            },
        )

    truncated = await connectors.run_rest_sync(
        _target("/v1/records"),
        {},
        settings,
        transport=httpx.MockTransport(truncating_handler),
    )
    assert truncated.status == "completed"
    assert truncated.records_fetched == 1
    assert truncated.summary["truncated"] is True

    def unsafe_handler(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(
            200,
            json={
                "items": [{"id": 1}],
                "next": "https://unlisted.example.test/v1/records?page=2",
            },
        )

    rejected = await connectors.run_rest_sync(
        _target("/v1/records"),
        {},
        settings,
        transport=httpx.MockTransport(unsafe_handler),
    )
    assert rejected.status == "failed"
    assert rejected.error_message is not None
    assert "pagination link was rejected" in rejected.error_message
    assert "INTEGRATION_ALLOWED_HOSTS" in rejected.error_message


def test_normalize_record_maps_shared_fields_and_bounds_attributes() -> None:
    normalized = connectors.normalize_record(
        {
            "id": 123,
            "name": "  Synthetic policy  ",
            "state": "draft",
            "owner": "Avery",
            "modified": "2026-01-02T03:04:05Z",
            "flag": True,
            "score": 1.5,
            "nested": {"skipped": True},
            "empty": "   ",
            "long": "x" * 600,
        },
        entity_type="read_records",
    )
    assert normalized.entity_type == "read_records"
    assert normalized.external_id == "123"
    assert normalized.title == "Synthetic policy"
    assert normalized.status == "draft"
    assert normalized.owner == "Avery"
    assert normalized.updated_at == "2026-01-02T03:04:05Z"
    assert normalized.attributes["flag"] is True
    assert normalized.attributes["score"] == 1.5
    assert len(normalized.attributes["long"]) == 500
    assert "nested" not in normalized.attributes
    assert "empty" not in normalized.attributes


@pytest.mark.asyncio
async def test_request_rate_limiter_enforces_minimum_interval() -> None:
    now = [0.0]
    sleeps: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)
        now[0] += seconds

    limiter = connectors.RequestRateLimiter(60, clock=lambda: now[0], sleep=fake_sleep)
    await limiter.wait()
    await limiter.wait()
    assert sleeps == [pytest.approx(1.0)]
    disabled = connectors.RequestRateLimiter(0)
    await disabled.wait()
    await disabled.wait()


def test_schedule_interval_validation() -> None:
    created = IntegrationCreate(
        connector_key="entra-id",
        name="Scheduled directory",
        sync_interval_minutes=60,
    )
    assert created.sync_interval_minutes == 60
    with pytest.raises(ValidationError):
        IntegrationCreate(
            connector_key="entra-id",
            name="Too frequent",
            sync_interval_minutes=4,
        )
    with pytest.raises(ValidationError):
        IntegrationCreate(
            connector_key="entra-id",
            name="Too rare",
            sync_interval_minutes=10081,
        )
    cleared = IntegrationUpdate(sync_interval_minutes=None)
    assert cleared.sync_interval_minutes is None
    assert cleared.model_fields_set == {"sync_interval_minutes"}
