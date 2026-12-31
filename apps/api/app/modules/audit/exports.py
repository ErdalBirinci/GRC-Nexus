"""Render tenant audit events as CSV or JSON export content."""

import csv
import io
import json
import uuid
from datetime import UTC, datetime

from app.modules.audit.schemas import AuditEventRead

AUDIT_CSV_COLUMNS = (
    "occurred_at",
    "action",
    "entity_type",
    "entity_id",
    "actor_user_id",
    "actor_membership_id",
    "request_id",
    "safe_metadata",
)


def _iso(value: datetime) -> str:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC).isoformat()
    return value.astimezone(UTC).isoformat()


def build_audit_events_csv(events: list[AuditEventRead]) -> str:
    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(AUDIT_CSV_COLUMNS)
    for event in events:
        writer.writerow(
            [
                _iso(event.occurred_at),
                event.action,
                event.entity_type,
                str(event.entity_id) if event.entity_id else "",
                str(event.actor_user_id) if event.actor_user_id else "",
                str(event.actor_membership_id) if event.actor_membership_id else "",
                event.request_id or "",
                json.dumps(event.safe_metadata, sort_keys=True),
            ]
        )
    return output.getvalue()


def build_audit_events_json(
    events: list[AuditEventRead],
    *,
    organization_id: uuid.UUID,
) -> str:
    payload = {
        "organization_id": str(organization_id),
        "generated_at": datetime.now(UTC).isoformat(),
        "data_classification": "synthetic-demo",
        "count": len(events),
        "items": [event.model_dump(mode="json") for event in events],
    }
    return json.dumps(payload, indent=2, sort_keys=True)
