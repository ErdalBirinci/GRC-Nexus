"""Unit tests for scheduled report timing, filenames and runner helpers."""

import uuid
from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.modules.reporting.schedules import compute_next_run_at
from app.report_scheduler import (
    build_export_filename,
    export_directory_from_env,
    export_file_path,
    write_export_file,
)


def test_daily_next_run_is_same_day_before_hour_and_next_day_after() -> None:
    before = datetime(2026, 12, 26, 5, 30, tzinfo=UTC)
    at_hour = datetime(2026, 12, 26, 6, 0, tzinfo=UTC)
    after_hour = datetime(2026, 12, 26, 6, 0, 1, tzinfo=UTC)
    assert compute_next_run_at("daily", 6, before) == at_hour
    assert compute_next_run_at("daily", 6, at_hour) == datetime(2026, 12, 27, 6, 0, tzinfo=UTC)
    assert compute_next_run_at("daily", 6, after_hour) == datetime(2026, 12, 27, 6, 0, tzinfo=UTC)


def test_weekly_next_run_uses_monday_schedule() -> None:
    saturday = datetime(2026, 12, 26, 10, 0, tzinfo=UTC)
    monday_before = datetime(2026, 12, 28, 5, 0, tzinfo=UTC)
    monday_after = datetime(2026, 12, 28, 6, 30, tzinfo=UTC)
    assert compute_next_run_at("weekly", 6, saturday) == datetime(2026, 12, 28, 6, 0, tzinfo=UTC)
    assert compute_next_run_at("weekly", 6, monday_before) == datetime(
        2026, 12, 28, 6, 0, tzinfo=UTC
    )
    assert compute_next_run_at("weekly", 6, monday_after) == datetime(2027, 1, 4, 6, 0, tzinfo=UTC)


def test_monthly_next_run_uses_first_day_and_rolls_over_year() -> None:
    assert compute_next_run_at("monthly", 6, datetime(2026, 12, 26, 10, 0, tzinfo=UTC)) == datetime(
        2027, 1, 1, 6, 0, tzinfo=UTC
    )
    assert compute_next_run_at("monthly", 6, datetime(2027, 1, 1, 5, 59, tzinfo=UTC)) == datetime(
        2027, 1, 1, 6, 0, tzinfo=UTC
    )
    assert compute_next_run_at("monthly", 6, datetime(2027, 1, 1, 6, 0, tzinfo=UTC)) == datetime(
        2027, 2, 1, 6, 0, tzinfo=UTC
    )


def test_next_run_treats_naive_datetime_as_utc_and_rejects_invalid_inputs() -> None:
    result = compute_next_run_at("daily", 6, datetime(2026, 12, 26, 5, 0))
    assert result == datetime(2026, 12, 26, 6, 0, tzinfo=UTC)
    assert result.tzinfo is UTC

    with pytest.raises(ValueError):
        compute_next_run_at("daily", 24, datetime(2026, 12, 26, 5, 0, tzinfo=UTC))
    with pytest.raises(ValueError):
        compute_next_run_at("hourly", 6, datetime(2026, 12, 26, 5, 0, tzinfo=UTC))


def test_export_filenames_are_sanitized_and_paths_reject_traversal(tmp_path: Path) -> None:
    started_at = datetime(2026, 12, 26, 6, 0, 5, tzinfo=UTC)
    filename = build_export_filename(" Monthly Board (Exec)! ", started_at, "pdf")
    assert filename == "20261226T060005Z-monthly-board-exec.pdf"
    assert build_export_filename("***", started_at, "csv") == "20261226T060005Z-report.csv"
    with pytest.raises(ValueError):
        build_export_filename("Board", started_at, "xlsx")

    tenant_id = uuid.uuid4()
    schedule_id = uuid.uuid4()
    path = export_file_path(tmp_path, tenant_id, schedule_id, filename)
    assert path == tmp_path / str(tenant_id) / str(schedule_id) / filename
    for unsafe in ("../escape.pdf", "nested/file.pdf", "nested\\file.pdf"):
        with pytest.raises(ValueError):
            export_file_path(tmp_path, tenant_id, schedule_id, unsafe)

    write_export_file(path, b"%PDF-1.4 synthetic")
    assert path.read_bytes() == b"%PDF-1.4 synthetic"
    assert not path.with_name(path.name + ".tmp").exists()


def test_export_directory_from_env_uses_default_and_override(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("REPORT_EXPORT_DIR", raising=False)
    assert export_directory_from_env() == Path("./var/report-schedules")
    monkeypatch.setenv("REPORT_EXPORT_DIR", str(tmp_path / "exports"))
    assert export_directory_from_env() == tmp_path / "exports"
