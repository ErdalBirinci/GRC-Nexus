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
