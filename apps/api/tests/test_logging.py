import json
import logging

from app.core.logging import JsonFormatter, request_id_var, safe_traceback


def test_json_formatter_includes_structured_fields_and_request_id() -> None:
    token = request_id_var.set("req-log-0001")
    try:
        record = logging.LogRecord(
            name="app.test",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="Request completed",
            args=(),
            exc_info=None,
        )
        record.event = "request.completed"
        record.method = "GET"
        record.path = "/api/v1/health/live"
        record.status_code = 200
        record.duration_ms = 1.25

        payload = json.loads(JsonFormatter().format(record))
    finally:
        request_id_var.reset(token)

    assert payload["level"] == "info"
    assert payload["message"] == "Request completed"
    assert payload["request_id"] == "req-log-0001"
    assert payload["event"] == "request.completed"
    assert payload["method"] == "GET"
    assert payload["path"] == "/api/v1/health/live"
    assert payload["status_code"] == 200
    assert payload["duration_ms"] == 1.25
    assert payload["timestamp"].endswith("Z")


def test_json_formatter_does_not_serialize_exception_messages() -> None:
    try:
        raise RuntimeError("topsecret value")
    except RuntimeError as exc:
        traceback_text = safe_traceback(exc)

    record = logging.LogRecord(
        name="app.test",
        level=logging.ERROR,
        pathname=__file__,
        lineno=1,
        msg="Unhandled error",
        args=(),
        exc_info=None,
    )
    record.error_type = "RuntimeError"
    record.traceback = traceback_text
    payload_text = JsonFormatter().format(record)

    assert "RuntimeError" in payload_text
    assert "topsecret" not in payload_text
