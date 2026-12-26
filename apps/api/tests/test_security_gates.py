"""Unit tests for Phase 7 security gates: rate limiting, malware scanning and audit shipping."""

import asyncio
import json
import logging
import socket
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from pydantic import ValidationError

from app.core.audit import (
    AuditAction,
    AuditEvent,
    configure_audit_shipping,
    discard_pending_audit_events,
    emit_audit_event_for_shipping,
    emit_committed_audit_events,
    is_audit_shipping_enabled,
    queue_audit_event_for_shipping,
)
from app.core.config import AppEnvironment, MalwareScannerBackend, Settings
from app.core.errors import AppError
from app.core.logging import JsonFormatter
from app.core.malware import (
    ClamAVMalwareScanner,
    MalwareDetectedError,
    MalwareScannerUnavailableError,
    MalwareScanResult,
    NoopMalwareScanner,
    ScanOutcome,
    create_malware_scanner,
    inspect_upload,
)
from app.core.rate_limit import (
    compute_retry_after,
    consume_rate_limit,
    evaluate_rate_limit,
    hash_rate_limit_identifier,
    rate_limit_key,
)


def make_settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "_env_file": None,
        "database_url": "postgresql+asyncpg://grc_nexus:pw@db.test:5432/grc_nexus",
    }
    values.update(overrides)
    return Settings(**values)  # type: ignore[arg-type]


async def test_rate_limit_key_hashes_identifiers_and_keeps_host() -> None:
    key = rate_limit_key("auth.invitation_login", "203.0.113.7", identifier="secret-token")

    assert key.startswith("auth.invitation_login:203.0.113.7:")
    assert "secret-token" not in key
    assert key.endswith(hash_rate_limit_identifier("secret-token"))
    assert rate_limit_key("auth.login", "") == "auth.login:unknown"


async def test_rate_limit_decision_and_retry_after() -> None:
    now = datetime(2026, 12, 26, 12, 0, 0, tzinfo=UTC)
    window_start = now - timedelta(seconds=15)

    assert compute_retry_after(window_start, now=now, window_seconds=60) == 45
    assert (
        evaluate_rate_limit(
            count=3,
            window_start=window_start,
            max_requests=3,
            window_seconds=60,
            now=now,
        )
        is None
    )
    assert (
        evaluate_rate_limit(
            count=4,
            window_start=window_start,
            max_requests=3,
            window_seconds=60,
            now=now,
        )
        == 45
    )


class _FakeResult:
    def __init__(self, row: tuple[int, datetime]) -> None:
        self._row = row

    def one(self) -> tuple[int, datetime]:
        return self._row


class _FakeSession:
    def __init__(self, row: tuple[int, datetime]) -> None:
        self._row = row
        self.committed = False

    async def execute(self, statement: object, params: dict[str, object]) -> _FakeResult:
        assert params["key"] == "auth.login:203.0.113.7"
        return _FakeResult(self._row)

    async def commit(self) -> None:
        self.committed = True


class _FakeSessionFactory:
    def __init__(self, row: tuple[int, datetime]) -> None:
        self.session = _FakeSession(row)

    def __call__(self) -> Any:
        return self

    async def __aenter__(self) -> _FakeSession:
        return self.session

    async def __aexit__(self, *args: object) -> None:
        return None


async def test_consume_rate_limit_commits_window_and_reports_exhaustion() -> None:
    now = datetime(2026, 12, 26, 12, 0, 0, tzinfo=UTC)
    window_start = now - timedelta(seconds=10)

    allowed_factory = _FakeSessionFactory((2, window_start))
    assert (
        await consume_rate_limit(
            allowed_factory,  # type: ignore[arg-type]
            key="auth.login:203.0.113.7",
            max_requests=2,
            window_seconds=60,
            now=now,
        )
        is None
    )
    assert allowed_factory.session.committed is True

    blocked_factory = _FakeSessionFactory((3, window_start))
    assert (
        await consume_rate_limit(
            blocked_factory,  # type: ignore[arg-type]
            key="auth.login:203.0.113.7",
            max_requests=2,
            window_seconds=60,
            now=now,
        )
        == 50
    )


@pytest.mark.parametrize("environment", [AppEnvironment.STAGING, AppEnvironment.PRODUCTION])
async def test_staging_and_production_require_auth_rate_limits(
    environment: AppEnvironment,
) -> None:
    with pytest.raises(ValidationError, match="AUTH_RATE_LIMIT_ENABLED"):
        make_settings(
            app_env=environment,
            app_public_url="https://app.example.test",
            smtp_security="starttls",
            malware_scanner_backend="clamav",
            auth_rate_limit_enabled=False,
        )


@pytest.mark.parametrize("environment", [AppEnvironment.STAGING, AppEnvironment.PRODUCTION])
async def test_staging_and_production_reject_noop_malware_scanner(
    environment: AppEnvironment,
) -> None:
    with pytest.raises(ValidationError, match="MALWARE_SCANNER_BACKEND=noop"):
        make_settings(
            app_env=environment,
            app_public_url="https://app.example.test",
            smtp_security="starttls",
            malware_scanner_backend="noop",
        )


async def test_scanner_factory_selects_backend() -> None:
    assert isinstance(create_malware_scanner(make_settings()), NoopMalwareScanner)
    scanner = create_malware_scanner(
        make_settings(
            malware_scanner_backend="clamav",
            clamav_host="clamav.test",
            clamav_port=3311,
            clamav_timeout_seconds=2,
        )
    )
    assert isinstance(scanner, ClamAVMalwareScanner)


async def test_noop_scanner_reports_not_scanned() -> None:
    result = await NoopMalwareScanner().scan(b"synthetic bytes")
    assert result == MalwareScanResult(outcome=ScanOutcome.NOT_SCANNED)
    assert result.clean is False


async def _start_clamd_stub(
    response: bytes,
) -> tuple[asyncio.AbstractServer, int, list[bytes]]:
    received: list[bytes] = []

    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            prefix = await reader.readexactly(len(b"zINSTREAM\0"))
            assert prefix == b"zINSTREAM\0"
            chunks = bytearray()
            while True:
                length_bytes = await reader.readexactly(4)
                length = int.from_bytes(length_bytes, "big")
                if length == 0:
                    break
                chunks.extend(await reader.readexactly(length))
            received.append(bytes(chunks))
            writer.write(response)
            await writer.drain()
        finally:
            writer.close()
            await writer.wait_closed()

    server = await asyncio.start_server(handle, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    return server, port, received


async def test_clamav_scanner_streams_file_and_parses_clean_response() -> None:
    server, port, received = await _start_clamd_stub(b"stream: OK\0")
    try:
        scanner = ClamAVMalwareScanner(host="127.0.0.1", port=port, timeout_seconds=2)
        result = await scanner.scan(b"%PDF-1.7\nsynthetic")
    finally:
        server.close()
        await server.wait_closed()

    assert result.clean is True
    assert received == [b"%PDF-1.7\nsynthetic"]


async def test_clamav_scanner_reports_infected_signature() -> None:
    server, port, _ = await _start_clamd_stub(b"stream: Eicar-Signature FOUND\0")
    try:
        scanner = ClamAVMalwareScanner(host="127.0.0.1", port=port, timeout_seconds=2)
        with pytest.raises(MalwareDetectedError) as exc_info:
            await scanner.scan(b"malicious")
    finally:
        server.close()
        await server.wait_closed()

    assert exc_info.value.signature == "Eicar-Signature"


async def test_clamav_scanner_treats_error_response_as_unavailable() -> None:
    server, port, _ = await _start_clamd_stub(b"stream: INSTREAM size limit exceeded. ERROR\0")
    try:
        scanner = ClamAVMalwareScanner(host="127.0.0.1", port=port, timeout_seconds=2)
        with pytest.raises(MalwareScannerUnavailableError):
            await scanner.scan(b"x")
    finally:
        server.close()
        await server.wait_closed()


async def test_clamav_scanner_fails_closed_on_connection_error() -> None:
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()

    scanner = ClamAVMalwareScanner(host="127.0.0.1", port=port, timeout_seconds=1)
    with pytest.raises(MalwareScannerUnavailableError):
        await scanner.scan(b"x")


class _FakeScanner:
    def __init__(self, behaviour: str) -> None:
        self.behaviour = behaviour

    async def scan(self, data: bytes) -> MalwareScanResult:
        if self.behaviour == "infected":
            raise MalwareDetectedError("Eicar-Test-Signature")
        if self.behaviour == "unavailable":
            raise MalwareScannerUnavailableError("offline")
        if self.behaviour == "not_clean":
            return MalwareScanResult(outcome=ScanOutcome.INFECTED)
        return MalwareScanResult(outcome=ScanOutcome.CLEAN)


async def test_inspect_upload_returns_safe_decisions_and_signature() -> None:
    clean = await inspect_upload(_FakeScanner("clean"), b"data")  # type: ignore[arg-type]
    not_scanned = await inspect_upload(NoopMalwareScanner(), b"data")
    infected = await inspect_upload(_FakeScanner("infected"), b"data")  # type: ignore[arg-type]
    infected_without_signature = await inspect_upload(
        _FakeScanner("not_clean"),
        b"data",  # type: ignore[arg-type]
    )

    assert clean.status == "clean"
    assert not_scanned.status == "not_scanned"
    assert infected.status == "infected"
    assert infected.signature == "Eicar-Test-Signature"
    assert infected_without_signature.status == "infected"
    assert infected_without_signature.signature is None

    with pytest.raises(AppError) as exc_info:
        await inspect_upload(_FakeScanner("unavailable"), b"data")  # type: ignore[arg-type]
    assert exc_info.value.status_code == 503
    assert exc_info.value.code == "malware_scanner_unavailable"


def _shipped_audit_event() -> AuditEvent:
    return AuditEvent(
        id="00000000-0000-0000-0000-000000000001",
        tenant_id="00000000-0000-0000-0000-000000000010",
        actor_user_id="00000000-0000-0000-0000-000000000011",
        actor_membership_id="00000000-0000-0000-0000-000000000012",
        action=AuditAction.RISK_CREATED.value,
        entity_type="risk",
        entity_id="00000000-0000-0000-0000-000000000013",
        request_id="req-audit-0001",
        source_ip="203.0.113.9",
        safe_metadata={"secret": "not-shipped"},
    )


async def test_audit_shipping_is_disabled_by_default_and_emits_safe_fields(
    caplog: pytest.LogCaptureFixture,
) -> None:
    configure_audit_shipping(False)
    try:
        with caplog.at_level(logging.INFO, logger="grc_nexus.audit.ship"):
            emit_audit_event_for_shipping(_shipped_audit_event())
        assert caplog.records == []

        configure_audit_shipping(True)
        assert is_audit_shipping_enabled() is True
        with caplog.at_level(logging.INFO, logger="grc_nexus.audit.ship"):
            emit_audit_event_for_shipping(_shipped_audit_event())
    finally:
        configure_audit_shipping(False)

    assert len(caplog.records) == 1
    record = caplog.records[0]
    assert record.name == "grc_nexus.audit.ship"
    payload = json.loads(JsonFormatter().format(record))
    assert payload["event"] == "audit.event"
    assert payload["audit_event_id"] == "00000000-0000-0000-0000-000000000001"
    assert payload["audit_action"] == "risk.created"
    assert payload["audit_organization_id"] == "00000000-0000-0000-0000-000000000010"
    assert payload["audit_actor_user_id"] == "00000000-0000-0000-0000-000000000011"
    assert payload["audit_actor_membership_id"] == "00000000-0000-0000-0000-000000000012"
    assert payload["audit_target_type"] == "risk"
    assert payload["audit_target_id"] == "00000000-0000-0000-0000-000000000013"
    assert payload["audit_outcome"] == "success"
    assert payload["audit_request_id"] == "req-audit-0001"
    assert "not-shipped" not in json.dumps(payload)
    assert "source_ip" not in payload


def test_audit_shipping_emits_only_after_commit(caplog: pytest.LogCaptureFixture) -> None:
    class _FakeSyncSession:
        def __init__(self) -> None:
            self.info: dict[str, list[object]] = {}

    session = _FakeSyncSession()
    event = _shipped_audit_event()
    configure_audit_shipping(True)
    try:
        with caplog.at_level(logging.INFO, logger="grc_nexus.audit.ship"):
            queue_audit_event_for_shipping(session, event)  # type: ignore[arg-type]
            assert caplog.records == []
            emit_committed_audit_events(session)  # type: ignore[arg-type]
            assert len(caplog.records) == 1
            queue_audit_event_for_shipping(session, event)  # type: ignore[arg-type]
            discard_pending_audit_events(session)  # type: ignore[arg-type]
            emit_committed_audit_events(session)  # type: ignore[arg-type]
            assert len(caplog.records) == 1
    finally:
        configure_audit_shipping(False)


async def test_audit_shipping_marks_failed_auth_action(
    caplog: pytest.LogCaptureFixture,
) -> None:
    event = _shipped_audit_event()
    event.action = AuditAction.AUTH_LOGIN_FAILED.value
    configure_audit_shipping(True)
    try:
        with caplog.at_level(logging.INFO, logger="grc_nexus.audit.ship"):
            emit_audit_event_for_shipping(event)
    finally:
        configure_audit_shipping(False)

    assert caplog.records[0].audit_outcome == "failure"


async def test_malware_scanner_backend_enum_values() -> None:
    assert MalwareScannerBackend.NOOP.value == "noop"
    assert MalwareScannerBackend.CLAMAV.value == "clamav"
