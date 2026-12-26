"""Unit tests for the durable audit shipper."""

from __future__ import annotations

import hashlib
import json
import logging
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from pydantic import SecretStr

from app.audit_shipper import (
    AuditOutbox,
    DeliveryError,
    FileDeliverySink,
    HttpsDeliverySink,
    OutboxMessage,
    ShipperConfigError,
    build_delivery_sink,
    delivery_record,
    next_failure_state,
    retry_delay_seconds,
    safe_error_code,
    validate_collector_url,
)
from app.core.config import Settings

NOW = datetime(2026, 12, 26, 10, 0, tzinfo=UTC)


def _message(
    *,
    payload: dict[str, object] | None = None,
    attempts: int = 0,
) -> OutboxMessage:
    tenant_id = uuid.uuid4()
    audit_event_id = uuid.uuid4()
    return OutboxMessage(
        outbox_id=uuid.uuid4(),
        tenant_id=tenant_id,
        audit_event_id=audit_event_id,
        payload=payload
        if payload is not None
        else {
            "audit_event_id": str(audit_event_id),
            "tenant_id": str(tenant_id),
            "action": "control.created",
            "entity_type": "control",
            "safe_metadata": {"fields": ["name"]},
        },
        attempts=attempts,
        created_at=NOW,
    )


def _settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "_env_file": None,
        "app_env": "test",
        "database_url": "postgresql+asyncpg://app:pw@db.test:5432/grc_nexus",
        "log_level": "WARNING",
    }
    values.update(overrides)
    return Settings(**values)  # type: ignore[arg-type]


def test_delivery_record_allowlists_safe_fields_and_strips_extras() -> None:
    message = _message(
        payload={
            "audit_event_id": "original",
            "tenant_id": "original",
            "action": "control.created",
            "entity_type": "control",
            "actor_membership_id": None,
            "request_id": "req-1",
            "safe_metadata": {"fields": ["name"]},
            "source_ip": "203.0.113.5",
            "credentials": "synthetic-secret-value",
            "raw_body": "secret-body",
        }
    )

    record = delivery_record(message)

    assert record["outbox_id"] == str(message.outbox_id)
    assert record["audit_event_id"] == str(message.audit_event_id)
    assert record["tenant_id"] == str(message.tenant_id)
    assert record["action"] == "control.created"
    assert record["request_id"] == "req-1"
    assert "source_ip" not in record
    assert "credentials" not in record
    assert "raw_body" not in record
    assert "synthetic-secret-value" not in json.dumps(record)


def test_retry_delay_is_exponential_and_capped() -> None:
    assert retry_delay_seconds(1) == 5
    assert retry_delay_seconds(2) == 10
    assert retry_delay_seconds(3) == 20
    assert retry_delay_seconds(10) == 2560
    assert retry_delay_seconds(20) == 3600


def test_next_failure_state_backs_off_then_dead_letters() -> None:
    status, available = next_failure_state(1, NOW, 10)
    assert status == "pending"
    assert available == NOW + timedelta(seconds=5)

    status, available = next_failure_state(9, NOW, 10)
    assert status == "pending"
    assert available == NOW + timedelta(seconds=1280)

    status, available = next_failure_state(10, NOW, 10)
    assert status == "dead_letter"
    assert available == NOW


def test_safe_error_code_never_includes_exception_message() -> None:
    error = DeliveryError("collector_http_503")
    assert safe_error_code(error) == "collector_http_503"
    assert safe_error_code(RuntimeError("secret-token-value")) == "RuntimeError"


@pytest.mark.asyncio
async def test_file_sink_appends_one_json_line_per_event(tmp_path: Path) -> None:
    path = tmp_path / "nested" / "audit-outbox.jsonl"
    sink = FileDeliverySink(path)
    first = _message()
    second = _message()

    await sink.deliver([first, second])
    await sink.deliver([_message()])
    await sink.aclose()

    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 3
    decoded = [json.loads(line) for line in lines]
    assert decoded[0]["outbox_id"] == str(first.outbox_id)
    assert decoded[0]["audit_event_id"] == str(first.audit_event_id)
    assert decoded[1]["outbox_id"] == str(second.outbox_id)
    assert "source_ip" not in decoded[0]


@pytest.mark.asyncio
async def test_https_sink_posts_batch_with_token_and_idempotency(
    caplog: pytest.LogCaptureFixture,
) -> None:
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(202, json={"accepted": 1})

    token = "synthetic-collector-token-0001"
    sink = HttpsDeliverySink(
        "https://collector.example.test/v1/audit-events",
        token=SecretStr(token),
        timeout_seconds=5.0,
        transport=httpx.MockTransport(handler),
    )
    message = _message()
    with caplog.at_level(logging.DEBUG):
        await sink.deliver([message])
    await sink.aclose()

    assert len(captured) == 1
    request = captured[0]
    assert request.method == "POST"
    assert str(request.url) == "https://collector.example.test/v1/audit-events"
    assert request.headers["Authorization"] == f"Bearer {token}"
    expected_key = hashlib.sha256(message.outbox_id.hex.encode("ascii")).hexdigest()
    assert request.headers["Idempotency-Key"] == f"batch-{expected_key}"
    body = json.loads(request.content.decode("utf-8"))
    assert body["events"][0]["audit_event_id"] == str(message.audit_event_id)
    assert token not in caplog.text


@pytest.mark.asyncio
async def test_https_sink_classifies_http_and_size_failures_without_body_leak() -> None:
    def status_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, text="collector-secret-error-body")

    sink = HttpsDeliverySink(
        "https://collector.example.test/v1/audit-events",
        token=None,
        timeout_seconds=5.0,
        transport=httpx.MockTransport(status_handler),
    )
    with pytest.raises(DeliveryError) as exc_info:
        await sink.deliver([_message()])
    await sink.aclose()
    assert exc_info.value.code == "collector_http_503"
    assert "collector-secret-error-body" not in str(exc_info.value)

    def large_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"x" * 70_000)

    large_sink = HttpsDeliverySink(
        "https://collector.example.test/v1/audit-events",
        token=None,
        timeout_seconds=5.0,
        transport=httpx.MockTransport(large_handler),
    )
    with pytest.raises(DeliveryError) as large_exc:
        await large_sink.deliver([_message()])
    await large_sink.aclose()
    assert large_exc.value.code == "collector_response_too_large"


def test_collector_url_requires_https_and_rejects_embedded_credentials() -> None:
    assert validate_collector_url("https://collector.example.test/v1/audit-events") == (
        "https://collector.example.test/v1/audit-events"
    )
    for bad in (
        "http://collector.example.test/v1/audit-events",
        "https://user:pw@collector.example.test/v1/audit-events",
        "https://collector.example.test/v1/audit-events#frag",
        "",
    ):
        with pytest.raises(ShipperConfigError):
            validate_collector_url(bad)


def test_build_sink_prefers_url_and_fails_when_no_target(tmp_path: Path) -> None:
    sink = build_delivery_sink(
        _settings(
            audit_shipper_url="https://collector.example.test/v1/audit-events",
            audit_shipper_file_path=str(tmp_path / "outbox.jsonl"),
        )
    )
    assert isinstance(sink, HttpsDeliverySink)

    file_sink = build_delivery_sink(_settings(audit_shipper_file_path=str(tmp_path / "out.jsonl")))
    assert isinstance(file_sink, FileDeliverySink)
    with pytest.raises(ShipperConfigError):
        build_delivery_sink(_settings(audit_shipper_file_path=""))


def test_outbox_model_matches_table_name() -> None:
    assert AuditOutbox.__tablename__ == "audit_outbox"
