"""Bootstrap the local least-privilege application database role.

This is for local development and tests only. Production role provisioning belongs
in the deployment's secret and database administration process.
"""

import asyncio
import re
import sys

from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import AppEnvironment, Settings, get_settings

_ROLE_PATTERN = re.compile(r"^[a-z][a-z0-9_]{0,62}$")
TABLE_GRANTS = {
    "users": "SELECT, INSERT",
    "permissions": "SELECT",
    "organizations": "SELECT, UPDATE",
    "organization_memberships": "SELECT, INSERT, UPDATE",
    "roles": "SELECT, INSERT, UPDATE",
    "role_permissions": "SELECT, INSERT, DELETE",
    "membership_roles": "SELECT, INSERT, DELETE",
    "audit_events": "SELECT, INSERT",
    "organization_invitations": "SELECT, INSERT, UPDATE",
    "failed_email_addresses": "SELECT, INSERT, UPDATE, DELETE",
    "email_bounce_reports": "SELECT, INSERT, DELETE",
    "invitation_email_reminders": "SELECT, INSERT, UPDATE, DELETE",
    "invitation_email_outbox": "SELECT, INSERT, UPDATE",
    "invitation_email_rate_limits": "SELECT, INSERT, UPDATE, DELETE",
    "application_metrics": "SELECT, INSERT, UPDATE",
    "oidc_login_transactions": "SELECT, INSERT, UPDATE, DELETE",
    "user_sessions": "SELECT, INSERT, UPDATE",
    "frameworks": "SELECT",
    "requirements": "SELECT",
    "controls": "SELECT, INSERT, UPDATE",
    "control_requirement_mappings": "SELECT, INSERT, UPDATE",
    "control_assessments": "SELECT, INSERT",
    "control_status_history": "SELECT, INSERT",
    "soa_entries": "SELECT, INSERT, UPDATE",
    "risk_categories": "SELECT",
    "risks": "SELECT, INSERT, UPDATE",
    "risk_controls": "SELECT, INSERT, UPDATE, DELETE",
    "risk_treatments": "SELECT, INSERT, UPDATE",
    "risk_status_history": "SELECT, INSERT",
    "evidence_items": "SELECT, INSERT, UPDATE",
    "evidence_versions": "SELECT, INSERT",
    "documents": "SELECT, INSERT, UPDATE",
    "document_versions": "SELECT, INSERT, UPDATE",
    "quarantined_uploads": "SELECT, INSERT, UPDATE",
    "audits": "SELECT, INSERT, UPDATE",
    "audit_controls": "SELECT, INSERT, UPDATE, DELETE",
    "audit_tests": "SELECT, INSERT, UPDATE",
    "findings": "SELECT, INSERT, UPDATE",
    "actions": "SELECT, INSERT, UPDATE",
    "action_comments": "SELECT, INSERT",
    "action_evidence_links": "SELECT, INSERT, DELETE",
    "api_rate_limits": "SELECT, INSERT, UPDATE, DELETE",
    "assets": "SELECT, INSERT, UPDATE",
    "risk_acceptances": "SELECT, INSERT, UPDATE",
    "notifications": "SELECT, INSERT, UPDATE",
    "approval_requests": "SELECT, INSERT, UPDATE",
    "report_schedules": "SELECT, INSERT, UPDATE, DELETE",
    "report_schedule_runs": "SELECT, INSERT, UPDATE",
    "vendors": "SELECT, INSERT, UPDATE",
    "vendor_assessments": "SELECT, INSERT, UPDATE",
    "vendor_questionnaires": "SELECT, INSERT, UPDATE",
    "vendor_questionnaire_answers": "SELECT, INSERT, UPDATE",
    "ai_drafts": "SELECT, INSERT",
    "integrations": "SELECT, INSERT, UPDATE",
    "integration_sync_runs": "SELECT, INSERT, UPDATE",
    "integration_oauth_states": "SELECT, INSERT, UPDATE, DELETE",
    "processing_activities": "SELECT, INSERT, UPDATE",
    "dpias": "SELECT, INSERT, UPDATE",
    "data_subject_requests": "SELECT, INSERT, UPDATE",
    "automation_workflows": "SELECT, INSERT, UPDATE",
    "automation_runs": "SELECT, INSERT, UPDATE",
    "automation_run_steps": "SELECT, INSERT, UPDATE",
    "privacy_breaches": "SELECT, INSERT, UPDATE",
    "privacy_transfers": "SELECT, INSERT, UPDATE",
    "privacy_consents": "SELECT, INSERT, UPDATE",
    "evidence_links": "SELECT, INSERT, DELETE",
    "remediation_escalations": "SELECT, INSERT, UPDATE",
    "job_queue": "SELECT, INSERT, UPDATE",
    "framework_versions": "SELECT, INSERT, UPDATE",
    "cross_framework_mappings": "SELECT, INSERT, UPDATE",
    "ai_systems": "SELECT, INSERT, UPDATE",
    "regulatory_updates": "SELECT, INSERT, UPDATE",
}


async def ensure_app_role(admin_database_url: str, app_database_url: str) -> None:
    admin = make_url(admin_database_url)
    app = make_url(app_database_url)
    role = app.username
    password = app.password
    if not role or not _ROLE_PATTERN.fullmatch(role):
        raise ValueError("Application database role name is not valid.")
    if not password:
        raise ValueError("Application database URL must contain a password.")
    if role == admin.username:
        raise ValueError("Application and admin database roles must differ.")
    if not admin.database or admin.database != app.database:
        raise ValueError("Application and admin database URLs must name the same database.")

    engine = create_async_engine(admin_database_url, poolclass=NullPool)
    try:
        async with engine.begin() as connection:
            quote = connection.dialect.identifier_preparer.quote
            role_ident = quote(role)
            database_ident = quote(admin.database)
            existing = await connection.scalar(
                text("SELECT 1 FROM pg_roles WHERE rolname = :role"),
                {"role": role},
            )
            if existing is None:
                await connection.execute(text(f"CREATE ROLE {role_ident} NOLOGIN"))
            password_literal = "'" + password.replace("'", "''") + "'"
            await connection.execute(
                text(
                    f"ALTER ROLE {role_ident} WITH LOGIN NOSUPERUSER NOBYPASSRLS "
                    f"NOCREATEDB NOCREATEROLE NOREPLICATION NOINHERIT "
                    f"PASSWORD {password_literal}"
                )
            )
            await connection.execute(
                text(f"REVOKE ALL PRIVILEGES ON DATABASE {database_ident} FROM {role_ident}")
            )
            await connection.execute(
                text(f"REVOKE ALL PRIVILEGES ON SCHEMA public FROM {role_ident}")
            )
            await connection.execute(
                text(f"REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA public FROM {role_ident}")
            )
            await connection.execute(
                text(f"REVOKE ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public FROM {role_ident}")
            )
            await connection.execute(
                text(f"GRANT CONNECT ON DATABASE {database_ident} TO {role_ident}")
            )
            await connection.execute(text(f"GRANT USAGE ON SCHEMA public TO {role_ident}"))
            for table, privileges in TABLE_GRANTS.items():
                await connection.execute(
                    text(f"GRANT {privileges} ON TABLE {quote(table)} TO {role_ident}")
                )
    finally:
        await engine.dispose()


def main() -> int:
    try:
        settings: Settings = get_settings()
    except ValidationError:
        print("Role bootstrap failed: invalid configuration.", file=sys.stderr)
        return 1
    if settings.app_env not in {AppEnvironment.LOCAL, AppEnvironment.TEST}:
        print(
            "Role bootstrap failed: disabled outside local and test environments.",
            file=sys.stderr,
        )
        return 1
    if settings.database_admin_url is None:
        print("Role bootstrap failed: DATABASE_ADMIN_URL is required.", file=sys.stderr)
        return 1
    try:
        asyncio.run(ensure_app_role(settings.database_admin_url, settings.database_url))
    except Exception as exc:  # noqa: BLE001 - CLI failure message must not expose secrets
        print(f"Role bootstrap failed ({type(exc).__name__}).", file=sys.stderr)
        return 1
    print("Application database role is ready.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
