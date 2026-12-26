import asyncio

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from alembic import command

pytestmark = pytest.mark.integration

TENANT_TABLES = (
    "organizations",
    "organization_memberships",
    "roles",
    "role_permissions",
    "membership_roles",
    "audit_events",
    "organization_invitations",
    "failed_email_addresses",
    "email_bounce_reports",
    "invitation_email_reminders",
    "invitation_email_outbox",
    "frameworks",
    "requirements",
    "controls",
    "control_requirement_mappings",
    "control_assessments",
    "control_status_history",
    "soa_entries",
    "risk_categories",
    "risks",
    "risk_controls",
    "risk_treatments",
    "risk_status_history",
    "evidence_items",
    "evidence_versions",
    "documents",
    "document_versions",
    "audits",
    "audit_controls",
    "audit_tests",
    "findings",
    "actions",
    "action_comments",
    "action_evidence_links",
    "assets",
    "risk_acceptances",
    "notifications",
    "approval_requests",
    "report_schedules",
    "report_schedule_runs",
    "vendors",
    "vendor_assessments",
    "ai_drafts",
    "quarantined_uploads",
    "integrations",
    "integration_sync_runs",
    "processing_activities",
    "dpias",
    "data_subject_requests",
    "automation_workflows",
    "automation_runs",
    "automation_run_steps",
    "privacy_breaches",
    "privacy_transfers",
    "privacy_consents",
    "evidence_links",
    "remediation_escalations",
    "job_queue",
    "framework_versions",
    "cross_framework_mappings",
    "ai_systems",
    "regulatory_updates",
    "audit_outbox",
)


def _run_sql(database_url: str, *statements: str) -> None:
    async def run() -> None:
        engine = create_async_engine(database_url)
        try:
            async with engine.begin() as connection:
                for statement in statements:
                    await connection.execute(text(statement))
        finally:
            await engine.dispose()

    asyncio.run(run())


def _fetch_all(database_url: str, statement: str) -> list[tuple[object, ...]]:
    async def run() -> list[tuple[object, ...]]:
        engine = create_async_engine(database_url)
        try:
            async with engine.connect() as connection:
                result = await connection.execute(text(statement))
                return [tuple(row) for row in result.all()]
        finally:
            await engine.dispose()

    return asyncio.run(run())


def _table_exists(database_url: str, table_name: str) -> bool:
    rows = _fetch_all(database_url, f"SELECT to_regclass('public.{table_name}')")
    return rows[0][0] is not None


def test_there_is_one_migration_head(alembic_config: Config) -> None:
    heads = ScriptDirectory.from_config(alembic_config).get_heads()

    assert heads == ["0035_oauth_authorization_code"]


def test_clean_install_downgrade_and_reinstall(alembic_config: Config, database_url: str) -> None:
    _run_sql(
        database_url,
        "DROP SCHEMA public CASCADE",
        "CREATE SCHEMA public",
    )

    command.upgrade(alembic_config, "head")
    for table in (
        *TENANT_TABLES,
        "users",
        "permissions",
        "seed_runs",
        "alembic_version",
        "invitation_email_outbox",
        "invitation_email_rate_limits",
        "failed_email_addresses",
        "email_bounce_reports",
        "invitation_email_reminders",
        "evidence_items",
        "evidence_versions",
        "documents",
        "document_versions",
        "audits",
        "audit_controls",
        "audit_tests",
        "findings",
        "actions",
        "action_comments",
        "action_evidence_links",
        "application_metrics",
        "oidc_login_transactions",
        "integration_oauth_states",
        "user_sessions",
    ):
        assert _table_exists(database_url, table) is True

    rls_rows = _fetch_all(
        database_url,
        """
        SELECT relname, relrowsecurity, relforcerowsecurity
        FROM pg_class
        WHERE relname IN (
            'organizations',
            'organization_memberships',
            'roles',
            'role_permissions',
            'membership_roles',
            'audit_events',
            'organization_invitations',
            'failed_email_addresses',
            'email_bounce_reports',
            'invitation_email_reminders',
            'invitation_email_outbox',
            'frameworks',
            'requirements',
            'controls',
            'control_requirement_mappings',
            'control_assessments',
            'control_status_history',
            'soa_entries',
            'risk_categories',
            'risks',
            'risk_controls',
            'risk_treatments',
            'risk_status_history',
            'evidence_items',
            'evidence_versions',
            'documents',
            'document_versions',
            'audits',
            'audit_controls',
            'audit_tests',
            'findings',
            'actions',
            'action_comments',
            'action_evidence_links',
            'assets',
            'risk_acceptances',
            'notifications',
            'approval_requests',
            'report_schedules',
            'report_schedule_runs',
            'vendors',
            'vendor_assessments',
            'ai_drafts',
            'quarantined_uploads',
            'integrations',
            'integration_sync_runs',
            'processing_activities',
            'dpias',
            'data_subject_requests',
            'automation_workflows',
            'automation_runs',
            'automation_run_steps',
            'privacy_breaches',
            'privacy_transfers',
            'privacy_consents',
            'evidence_links',
            'remediation_escalations',
            'job_queue',
            'framework_versions',
            'cross_framework_mappings',
            'ai_systems',
            'regulatory_updates',
            'audit_outbox'
        )
        """,
    )
    assert len(rls_rows) == len(TENANT_TABLES)
    assert all(row[1] is True and row[2] is True for row in rls_rows)

    permission_count = _fetch_all(database_url, "SELECT count(*) FROM permissions")[0][0]
    assert permission_count == 48

    hardening_constraints = {
        row[0]
        for row in _fetch_all(
            database_url,
            """
            SELECT conname FROM pg_constraint
            WHERE conname IN (
                'uq_organization_memberships_tenant_id_user',
                'ck_audit_events_actor_pair_valid',
                'fk_audit_events_tenant_actor_membership_user'
            )
            """,
        )
    }
    assert len(hardening_constraints) == 3

    auth_policies = _fetch_all(
        database_url,
        """
        SELECT policyname FROM pg_policies
        WHERE schemaname = 'public'
          AND tablename = 'audit_events'
          AND policyname = 'auth_event_insert'
        """,
    )
    assert auth_policies == [("auth_event_insert",)]

    invitation_policies = _fetch_all(
        database_url,
        """
        SELECT policyname FROM pg_policies
        WHERE schemaname = 'public'
          AND tablename = 'organization_invitations'
        ORDER BY policyname
        """,
    )
    assert invitation_policies == [
        ("email_worker",),
        ("invitation_token_accept",),
        ("tenant_isolation",),
    ]

    outbox_policies = _fetch_all(
        database_url,
        """
        SELECT policyname FROM pg_policies
        WHERE schemaname = 'public'
          AND tablename = 'invitation_email_outbox'
        ORDER BY policyname
        """,
    )
    assert outbox_policies == [("email_worker",), ("tenant_isolation",)]

    failed_address_constraints = _fetch_all(
        database_url,
        """
        SELECT conname FROM pg_constraint
        WHERE conrelid = 'failed_email_addresses'::regclass AND contype = 'c'
        ORDER BY conname
        """,
    )
    assert [row[0] for row in failed_address_constraints] == [
        "ck_failed_email_addresses_bounce_count_valid",
        "ck_failed_email_addresses_bounce_type_valid",
        "ck_failed_email_addresses_reason_code_valid",
        "ck_failed_email_addresses_suppression_cleared_pair_valid",
        "ck_failed_email_addresses_suppression_requires_hard_bounce",
    ]
    bounce_report_policies = _fetch_all(
        database_url,
        """
        SELECT policyname FROM pg_policies
        WHERE schemaname = 'public' AND tablename = 'email_bounce_reports'
        ORDER BY policyname
        """,
    )
    assert bounce_report_policies == [("email_worker",), ("tenant_isolation",)]

    command.downgrade(alembic_config, "base")
    assert _table_exists(database_url, "organizations") is False
    assert _table_exists(database_url, "quarantined_uploads") is False
    assert _table_exists(database_url, "organization_invitations") is False
    assert _table_exists(database_url, "invitation_email_outbox") is False
    assert _table_exists(database_url, "invitation_email_rate_limits") is False
    assert _table_exists(database_url, "failed_email_addresses") is False
    assert _table_exists(database_url, "email_bounce_reports") is False
    assert _table_exists(database_url, "invitation_email_reminders") is False
    assert _table_exists(database_url, "evidence_items") is False
    assert _table_exists(database_url, "evidence_versions") is False
    assert _table_exists(database_url, "documents") is False
    assert _table_exists(database_url, "document_versions") is False
    assert _table_exists(database_url, "audits") is False
    assert _table_exists(database_url, "audit_controls") is False
    assert _table_exists(database_url, "audit_tests") is False
    assert _table_exists(database_url, "findings") is False
    assert _table_exists(database_url, "actions") is False
    assert _table_exists(database_url, "action_comments") is False
    assert _table_exists(database_url, "action_evidence_links") is False
    assert _table_exists(database_url, "application_metrics") is False
    assert _table_exists(database_url, "audit_events") is False
    assert _table_exists(database_url, "seed_runs") is False
    assert _table_exists(database_url, "oidc_login_transactions") is False
    assert _table_exists(database_url, "integration_oauth_states") is False
    assert _table_exists(database_url, "user_sessions") is False
    assert _table_exists(database_url, "controls") is False
    assert _table_exists(database_url, "frameworks") is False
    assert _table_exists(database_url, "risks") is False
    assert _table_exists(database_url, "risk_categories") is False

    command.upgrade(alembic_config, "head")
    assert _table_exists(database_url, "organizations") is True
    assert _table_exists(database_url, "audit_events") is True
    assert _table_exists(database_url, "controls") is True
    assert _table_exists(database_url, "soa_entries") is True
    assert _table_exists(database_url, "invitation_email_outbox") is True
    assert _table_exists(database_url, "invitation_email_rate_limits") is True
    assert _table_exists(database_url, "failed_email_addresses") is True
    assert _table_exists(database_url, "email_bounce_reports") is True
    assert _table_exists(database_url, "invitation_email_reminders") is True
    assert _table_exists(database_url, "evidence_items") is True
    assert _table_exists(database_url, "evidence_versions") is True
    assert _table_exists(database_url, "documents") is True
    assert _table_exists(database_url, "document_versions") is True
    assert _table_exists(database_url, "audits") is True
    assert _table_exists(database_url, "audit_controls") is True
    assert _table_exists(database_url, "audit_tests") is True
    assert _table_exists(database_url, "findings") is True
    assert _table_exists(database_url, "actions") is True
    assert _table_exists(database_url, "action_comments") is True
    assert _table_exists(database_url, "action_evidence_links") is True
    assert _table_exists(database_url, "application_metrics") is True
    assert _table_exists(database_url, "integration_oauth_states") is True
    assert _table_exists(database_url, "risks") is True
    assert _table_exists(database_url, "risk_treatments") is True
