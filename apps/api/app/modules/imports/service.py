"""CSV validation/import and XLSX template/export services for controls and risks."""

import csv
import io
import uuid
from datetime import date
from typing import Any

from pydantic import ValidationError
from sqlalchemy import and_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import AuditAction, record_audit_event
from app.core.errors import AppError
from app.core.permissions import PermissionCode
from app.core.tenant_context import TenantContext
from app.core.xlsx import build_xlsx
from app.modules.identity.models import OrganizationMembership, User
from app.modules.imports.schemas import (
    MAX_CSV_BYTES,
    MAX_CSV_ROWS,
    ImportResult,
    ImportRowError,
)
from app.modules.isms.models import Control, ControlStatusHistory
from app.modules.isms.schemas import ControlCreate
from app.modules.risks.models import Risk, RiskCategory, RiskStatusHistory
from app.modules.risks.schemas import RiskCreate

CONTROL_HEADERS = (
    "control_code",
    "title",
    "description",
    "control_domain",
    "control_type",
    "owner_membership_email",
    "implementation_status",
    "review_date",
)
RISK_HEADERS = (
    "risk_code",
    "title",
    "risk_statement",
    "cause",
    "event",
    "consequence",
    "category",
    "owner_membership_email",
    "treatment_option",
    "status",
    "inherent_likelihood",
    "inherent_impact",
    "review_date",
)
XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
_SCORING_MODEL_VERSION = "likelihood-impact-v1"


def parse_csv_table(
    csv_text: str,
    allowed_headers: tuple[str, ...],
    required_headers: tuple[str, ...],
) -> tuple[list[str], list[tuple[int, dict[str, str] | str]]]:
    """Parse CSV text into normalized row dictionaries or row-level error messages."""

    if len(csv_text.encode("utf-8")) > MAX_CSV_BYTES:
        raise AppError(422, "validation_error", "CSV input is too large.")
    reader = csv.reader(io.StringIO(csv_text.lstrip("\ufeff")), strict=True)
    try:
        header_row = next(reader)
    except StopIteration:
        raise AppError(422, "validation_error", "CSV input must include a header row.") from None
    except csv.Error as exc:
        raise AppError(422, "validation_error", f"CSV input is invalid: {exc}.") from None
    headers = [cell.strip().lower() for cell in header_row]
    if not headers or any(not item for item in headers):
        raise AppError(422, "validation_error", "CSV header contains an empty column name.")
    if len(set(headers)) != len(headers):
        raise AppError(422, "validation_error", "CSV header contains duplicate column names.")
    unknown = sorted(set(headers) - set(allowed_headers))
    if unknown:
        raise AppError(
            422,
            "validation_error",
            f"CSV header contains unknown columns: {', '.join(unknown)}.",
        )
    missing = [name for name in required_headers if name not in headers]
    if missing:
        raise AppError(
            422,
            "validation_error",
            f"CSV header is missing required columns: {', '.join(missing)}.",
        )

    rows: list[tuple[int, dict[str, str] | str]] = []
    try:
        for row_number, raw in enumerate(reader, start=2):
            if not any(cell.strip() for cell in raw):
                continue
            if len(rows) >= MAX_CSV_ROWS:
                raise AppError(
                    422,
                    "validation_error",
                    f"CSV input must contain at most {MAX_CSV_ROWS} rows.",
                )
            if len(raw) > len(headers):
                rows.append((row_number, "Row has more columns than the header."))
                continue
            padded = raw + [""] * (len(headers) - len(raw))
            rows.append(
                (
                    row_number,
                    {name: value.strip() for name, value in zip(headers, padded, strict=True)},
                )
            )
    except csv.Error as exc:
        raise AppError(422, "validation_error", f"CSV input is invalid: {exc}.") from None
    return headers, rows


def _validation_message(exc: ValidationError) -> str:
    messages: list[str] = []
    for error in exc.errors():
        location = ".".join(str(part) for part in error.get("loc", ()))
        text = str(error.get("msg", "Invalid value")).removeprefix("Value error, ")
        messages.append(f"{location}: {text}" if location else text)
    return "; ".join(messages)[:300] or "Invalid row values."


def _parse_date(value: str, field_name: str) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ValueError(f"{field_name} must use YYYY-MM-DD format.") from None


def _parse_int(value: str, field_name: str) -> int:
    try:
        return int(value)
    except ValueError:
        raise ValueError(f"{field_name} must be a whole number.") from None


async def _owner_map(session: AsyncSession, context: TenantContext) -> dict[str, uuid.UUID]:
    rows = (
        await session.execute(
            select(OrganizationMembership.id, User.email)
            .join(User, User.id == OrganizationMembership.user_id)
            .where(
                OrganizationMembership.tenant_id == context.organization_id,
                OrganizationMembership.status == "active",
                User.status == "active",
            )
        )
    ).all()
    return {email.lower(): membership_id for membership_id, email in rows}


def _resolve_owner(email: str, owners: dict[str, uuid.UUID]) -> uuid.UUID | None:
    if not email:
        return None
    normalized = email.strip().lower()
    if normalized not in owners:
        raise ValueError("Owner email was not found among active members.")
    return owners[normalized]


async def _category_map(session: AsyncSession, context: TenantContext) -> dict[str, uuid.UUID]:
    rows = (
        await session.execute(
            select(RiskCategory.id, RiskCategory.name).where(
                RiskCategory.tenant_id == context.organization_id
            )
        )
    ).all()
    return {name.lower(): category_id for category_id, name in rows}


async def _existing_codes(
    session: AsyncSession, model: Any, context: TenantContext, codes: list[str]
) -> set[str]:
    if not codes:
        return set()
    if model is Control:
        control_rows = await session.scalars(
            select(Control.control_code).where(
                Control.tenant_id == context.organization_id,
                Control.control_code.in_(codes),
            )
        )
        return set(control_rows)
    if model is Risk:
        risk_rows = await session.scalars(
            select(Risk.risk_code).where(
                Risk.tenant_id == context.organization_id,
                Risk.risk_code.in_(codes),
            )
        )
        return set(risk_rows)
    return set()


def _result(
    total_rows: int,
    created: int,
    dry_run: bool,
    errors: list[ImportRowError],
) -> ImportResult:
    return ImportResult(total_rows=total_rows, created=created, dry_run=dry_run, errors=errors)


async def import_controls(
    session: AsyncSession, context: TenantContext, csv_text: str, *, dry_run: bool
) -> ImportResult:
    context.require(PermissionCode.CONTROL_MANAGE)
    _headers, rows = parse_csv_table(csv_text, CONTROL_HEADERS, ("control_code", "title"))
    owners = await _owner_map(session, context)
    errors: list[ImportRowError] = []
    payloads: list[tuple[int, ControlCreate]] = []
    seen_codes: set[str] = set()

    for row_number, row in rows:
        if isinstance(row, str):
            errors.append(ImportRowError(row=row_number, message=row))
            continue
        try:
            payload = ControlCreate(
                control_code=row["control_code"],
                title=row["title"],
                description=row.get("description") or None,
                control_domain=row.get("control_domain") or None,
                control_type=row.get("control_type") or None,
                owner_membership_id=_resolve_owner(row.get("owner_membership_email", ""), owners),
                implementation_status=row.get("implementation_status") or "not_assessed",
                review_date=_parse_date(row.get("review_date", ""), "review_date"),
            )
        except ValidationError as exc:
            errors.append(ImportRowError(row=row_number, message=_validation_message(exc)))
            continue
        except ValueError as exc:
            errors.append(ImportRowError(row=row_number, message=str(exc)))
            continue
        if payload.control_code in seen_codes:
            errors.append(
                ImportRowError(
                    row=row_number,
                    message=f"Duplicate control code in CSV: {payload.control_code}.",
                )
            )
            continue
        seen_codes.add(payload.control_code)
        payloads.append((row_number, payload))

    existing = await _existing_codes(
        session, Control, context, [payload.control_code for _, payload in payloads]
    )
    if existing:
        for row_number, payload in payloads:
            if payload.control_code in existing:
                errors.append(
                    ImportRowError(
                        row=row_number,
                        message=f"A control with code {payload.control_code} already exists.",
                    )
                )
        payloads = [
            (row, payload) for row, payload in payloads if payload.control_code not in existing
        ]

    if errors:
        errors.sort(key=lambda item: item.row)
        return _result(len(rows), 0, dry_run, errors)
    if dry_run:
        return _result(len(rows), 0, True, [])

    try:
        for _row_number, payload in payloads:
            control = Control(
                tenant_id=context.organization_id,
                control_code=payload.control_code,
                title=payload.title,
                description=payload.description,
                control_domain=payload.control_domain,
                control_type=payload.control_type,
                owner_membership_id=payload.owner_membership_id,
                implementation_status=payload.implementation_status.value,
                review_date=payload.review_date,
            )
            session.add(control)
            await session.flush()
            session.add(
                ControlStatusHistory(
                    tenant_id=context.organization_id,
                    control_id=control.id,
                    from_status=None,
                    to_status=control.implementation_status,
                    changed_by_membership_id=context.membership_id,
                    source="manual",
                    note="Control imported from CSV",
                )
            )
            await record_audit_event(
                session,
                context=context,
                action=AuditAction.CONTROL_CREATED,
                entity_type="control",
                entity_id=control.id,
                metadata={
                    "control_code": control.control_code,
                    "initial_status": control.implementation_status,
                    "source": "csv_import",
                },
            )
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise AppError(409, "conflict", "A control with this code already exists.") from None
    return _result(len(rows), len(payloads), False, [])


async def import_risks(
    session: AsyncSession, context: TenantContext, csv_text: str, *, dry_run: bool
) -> ImportResult:
    context.require(PermissionCode.RISK_MANAGE)
    _headers, rows = parse_csv_table(
        csv_text,
        RISK_HEADERS,
        (
            "risk_code",
            "title",
            "risk_statement",
            "category",
            "inherent_likelihood",
            "inherent_impact",
        ),
    )
    owners = await _owner_map(session, context)
    categories = await _category_map(session, context)
    errors: list[ImportRowError] = []
    payloads: list[tuple[int, RiskCreate]] = []
    seen_codes: set[str] = set()

    for row_number, row in rows:
        if isinstance(row, str):
            errors.append(ImportRowError(row=row_number, message=row))
            continue
        category_name = row.get("category", "").strip()
        category_id = categories.get(category_name.lower()) if category_name else None
        if category_id is None:
            message = (
                "category is required."
                if not category_name
                else f"Risk category was not found: {category_name}."
            )
            errors.append(ImportRowError(row=row_number, message=message))
            continue
        try:
            payload = RiskCreate(
                risk_code=row["risk_code"],
                title=row["title"],
                risk_statement=row["risk_statement"],
                cause=row.get("cause") or None,
                event=row.get("event") or None,
                consequence=row.get("consequence") or None,
                category_id=category_id,
                owner_membership_id=_resolve_owner(row.get("owner_membership_email", ""), owners),
                treatment_option=row.get("treatment_option") or None,
                status=row.get("status") or "identified",
                inherent_likelihood=_parse_int(
                    row.get("inherent_likelihood", ""), "inherent_likelihood"
                ),
                inherent_impact=_parse_int(row.get("inherent_impact", ""), "inherent_impact"),
                review_date=_parse_date(row.get("review_date", ""), "review_date"),
            )
        except ValidationError as exc:
            errors.append(ImportRowError(row=row_number, message=_validation_message(exc)))
            continue
        except ValueError as exc:
            errors.append(ImportRowError(row=row_number, message=str(exc)))
            continue
        if payload.risk_code in seen_codes:
            errors.append(
                ImportRowError(
                    row=row_number,
                    message=f"Duplicate risk code in CSV: {payload.risk_code}.",
                )
            )
            continue
        seen_codes.add(payload.risk_code)
        payloads.append((row_number, payload))

    existing = await _existing_codes(
        session, Risk, context, [payload.risk_code for _, payload in payloads]
    )
    if existing:
        for row_number, payload in payloads:
            if payload.risk_code in existing:
                errors.append(
                    ImportRowError(
                        row=row_number,
                        message=f"A risk with code {payload.risk_code} already exists.",
                    )
                )
        payloads = [
            (row, payload) for row, payload in payloads if payload.risk_code not in existing
        ]

    if errors:
        errors.sort(key=lambda item: item.row)
        return _result(len(rows), 0, dry_run, errors)
    if dry_run:
        return _result(len(rows), 0, True, [])

    try:
        for _row_number, payload in payloads:
            inherent_score = payload.inherent_likelihood * payload.inherent_impact
            risk = Risk(
                tenant_id=context.organization_id,
                risk_code=payload.risk_code,
                title=payload.title,
                risk_statement=payload.risk_statement,
                cause=payload.cause,
                event=payload.event,
                consequence=payload.consequence,
                category_id=payload.category_id,
                owner_membership_id=payload.owner_membership_id,
                treatment_option=(
                    payload.treatment_option.value if payload.treatment_option is not None else None
                ),
                status=payload.status.value,
                inherent_likelihood=payload.inherent_likelihood,
                inherent_impact=payload.inherent_impact,
                inherent_score=inherent_score,
                scoring_model_version=_SCORING_MODEL_VERSION,
                review_date=payload.review_date,
            )
            session.add(risk)
            await session.flush()
            session.add(
                RiskStatusHistory(
                    tenant_id=context.organization_id,
                    risk_id=risk.id,
                    from_status=None,
                    to_status=risk.status,
                    changed_by_membership_id=context.membership_id,
                    source="manual",
                    note="Risk imported from CSV",
                )
            )
            await record_audit_event(
                session,
                context=context,
                action=AuditAction.RISK_CREATED,
                entity_type="risk",
                entity_id=risk.id,
                metadata={
                    "risk_code": risk.risk_code,
                    "initial_status": risk.status,
                    "inherent_score": risk.inherent_score,
                    "source": "csv_import",
                },
            )
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise AppError(409, "conflict", "A risk with this code already exists.") from None
    return _result(len(rows), len(payloads), False, [])


def controls_template(context: TenantContext) -> bytes:
    context.require(PermissionCode.CONTROL_READ)
    return build_xlsx("Controls", [list(CONTROL_HEADERS)])


def risks_template(context: TenantContext) -> bytes:
    context.require(PermissionCode.RISK_READ)
    return build_xlsx("Risks", [list(RISK_HEADERS)])


async def export_controls_xlsx(session: AsyncSession, context: TenantContext) -> bytes:
    context.require(PermissionCode.CONTROL_READ)
    owner_join = and_(
        OrganizationMembership.id == Control.owner_membership_id,
        OrganizationMembership.tenant_id == context.organization_id,
    )
    rows = (
        await session.execute(
            select(Control, User.email)
            .outerjoin(OrganizationMembership, owner_join)
            .outerjoin(User, User.id == OrganizationMembership.user_id)
            .where(Control.tenant_id == context.organization_id)
            .order_by(Control.control_code)
        )
    ).all()
    sheet: list[list[object]] = [list(CONTROL_HEADERS)]
    for control, owner_email in rows:
        sheet.append(
            [
                control.control_code,
                control.title,
                control.description,
                control.control_domain,
                control.control_type,
                owner_email,
                control.implementation_status,
                control.review_date,
            ]
        )
    return build_xlsx("Controls", sheet)


async def export_risks_xlsx(session: AsyncSession, context: TenantContext) -> bytes:
    context.require(PermissionCode.RISK_READ)
    owner_join = and_(
        OrganizationMembership.id == Risk.owner_membership_id,
        OrganizationMembership.tenant_id == context.organization_id,
    )
    category_join = and_(
        RiskCategory.id == Risk.category_id,
        RiskCategory.tenant_id == context.organization_id,
    )
    rows = (
        await session.execute(
            select(Risk, RiskCategory.name, User.email)
            .join(RiskCategory, category_join)
            .outerjoin(OrganizationMembership, owner_join)
            .outerjoin(User, User.id == OrganizationMembership.user_id)
            .where(Risk.tenant_id == context.organization_id)
            .order_by(Risk.risk_code)
        )
    ).all()
    sheet: list[list[object]] = [list(RISK_HEADERS)]
    for risk, category_name, owner_email in rows:
        sheet.append(
            [
                risk.risk_code,
                risk.title,
                risk.risk_statement,
                risk.cause,
                risk.event,
                risk.consequence,
                category_name,
                owner_email,
                risk.treatment_option,
                risk.status,
                risk.inherent_likelihood,
                risk.inherent_impact,
                risk.review_date,
            ]
        )
    return build_xlsx("Risks", sheet)
