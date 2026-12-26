"""Fixtures for tests that need a real PostgreSQL test database."""

import os
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from alembic.config import Config
from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from alembic import command
from app.core.config import AppEnvironment, AuthMode, Settings
from app.core.database import create_engine, create_session_factory
from app.db_bootstrap import ensure_app_role
from app.modules.identity.invitation_email_worker import InvitationEmailWorker
from app.modules.identity.models import (
    OrganizationMembership,
    Role,
    User,
)
from app.modules.isms.models import Framework, Requirement
from app.modules.organizations.models import Organization
from app.seed import run_all_seeds
from tests.email_fake import RecordingEmailSender

API_ROOT = Path(__file__).resolve().parents[2]
APP_TEST_ROLE = "grc_nexus_app_test"
APP_TEST_PASSWORD = "rls_test_only_not_a_secret"

_TRUNCATE_SQL = text(
    "TRUNCATE TABLE api_rate_limits, application_metrics, action_evidence_links, "
    "action_comments, actions, findings, audit_tests, audit_controls, audits, "
    "quarantined_uploads, document_versions, documents, evidence_links, evidence_versions, "
    "evidence_items, risk_status_history, "
    "risk_treatments, risk_controls, risk_acceptances, "
    "risks, risk_categories, soa_entries, control_status_history, control_assessments, "
    "control_requirement_mappings, controls, requirements, frameworks, audit_outbox, "
    "audit_events, framework_versions, cross_framework_mappings, "
    "notifications, approval_requests, report_schedule_runs, report_schedules, "
    "job_queue, remediation_escalations, ai_systems, regulatory_updates, "
    "automation_run_steps, automation_runs, automation_workflows, "
    "integration_sync_runs, integration_oauth_states, integrations, "
    "privacy_breaches, privacy_transfers, privacy_consents, "
    "data_subject_requests, dpias, processing_activities, "
    "ai_drafts, vendor_assessments, vendors, assets, "
    "membership_roles, role_permissions, invitation_email_rate_limits, "
    "invitation_email_reminders, email_bounce_reports, invitation_email_outbox, "
    "failed_email_addresses, organization_invitations, "
    "organization_memberships, roles, users, organizations, seed_runs, user_sessions, "
    "oidc_login_transactions"
)


def build_alembic_config(database_url: str) -> Config:
    config = Config(str(API_ROOT / "alembic.ini"))
    config.attributes["database_url"] = database_url
    return config


@pytest.fixture(scope="session")
def database_url() -> str:
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.fail(
            "TEST_DATABASE_URL must point to a dedicated PostgreSQL test database.",
            pytrace=False,
        )
    if not url.startswith("postgresql+asyncpg://"):
        pytest.fail(
            "TEST_DATABASE_URL must use the postgresql+asyncpg:// scheme.",
            pytrace=False,
        )
    return url


@pytest.fixture
def alembic_config(database_url: str) -> Config:
    return build_alembic_config(database_url)


@pytest.fixture(scope="session", autouse=True)
def migrated_database(database_url: str) -> None:
    command.upgrade(build_alembic_config(database_url), "head")


@pytest.fixture
async def clean_database(database_url: str) -> None:
    engine = create_async_engine(database_url)
    try:
        async with engine.begin() as connection:
            await connection.execute(_TRUNCATE_SQL)
    finally:
        await engine.dispose()


@pytest.fixture
def email_sender() -> RecordingEmailSender:
    return RecordingEmailSender()


@pytest.fixture
async def owner_session_factory(
    database_url: str,
) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    settings = Settings(
        _env_file=None,
        app_env=AppEnvironment.TEST,
        auth_mode=AuthMode.DISABLED,
        database_url=database_url,
        log_level="WARNING",
    )
    engine = create_engine(settings)
    try:
        yield create_session_factory(engine)
    finally:
        await engine.dispose()


@pytest.fixture
async def app_database_url(database_url: str) -> str:
    owner = make_url(database_url)
    app_url = owner.set(username=APP_TEST_ROLE, password=APP_TEST_PASSWORD)
    rendered = app_url.render_as_string(hide_password=False)
    await ensure_app_role(database_url, rendered)
    return rendered


@pytest.fixture
async def email_worker(
    app_database_url: str, email_sender: RecordingEmailSender
) -> AsyncIterator[InvitationEmailWorker]:
    settings = Settings(
        _env_file=None,
        app_env=AppEnvironment.TEST,
        auth_mode=AuthMode.DISABLED,
        database_url=app_database_url,
        cors_origins="http://allowed.example",
        app_public_url="http://allowed.example",
        log_level="WARNING",
        api_docs_enabled=False,
    )
    engine = create_engine(settings)
    try:
        yield InvitationEmailWorker(create_session_factory(engine), email_sender, settings)
    finally:
        await engine.dispose()


@pytest.fixture
async def phase1_data(
    clean_database: None,
    owner_session_factory: async_sessionmaker[AsyncSession],
) -> dict[str, Any]:
    outcomes = await run_all_seeds(owner_session_factory)
    assert [outcome.status for outcome in outcomes] == [
        "applied",
        "applied",
        "applied",
        "applied",
        "applied",
        "applied",
        "applied",
        "applied",
        "applied",
        "applied",
        "applied",
        "applied",
        "applied",
        "applied",
    ]

    async with owner_session_factory() as session:
        organizations = {
            slug: organization_id
            for organization_id, slug in (
                await session.execute(select(Organization.id, Organization.slug))
            ).all()
        }
        users = {
            subject: user_id
            for user_id, subject in (
                await session.execute(select(User.id, User.identity_provider_subject))
            ).all()
        }
        roles = {
            (slug, role_name): role_id
            for role_id, slug, role_name in (
                await session.execute(
                    select(Role.id, Organization.slug, Role.name).join(
                        Organization, Organization.id == Role.tenant_id
                    )
                )
            ).all()
        }
        memberships = {
            (slug, subject): membership_id
            for membership_id, slug, subject in (
                await session.execute(
                    select(
                        OrganizationMembership.id,
                        Organization.slug,
                        User.identity_provider_subject,
                    )
                    .join(Organization, Organization.id == OrganizationMembership.tenant_id)
                    .join(User, User.id == OrganizationMembership.user_id)
                )
            ).all()
        }
        frameworks = {
            code: framework_id
            for framework_id, code in (
                await session.execute(select(Framework.id, Framework.code))
            ).all()
        }
        requirements = {
            requirement_code: requirement_id
            for requirement_id, requirement_code in (
                await session.execute(select(Requirement.id, Requirement.requirement_code))
            ).all()
        }
    return {
        "organizations": organizations,
        "users": users,
        "roles": roles,
        "memberships": memberships,
        "frameworks": frameworks,
        "requirements": requirements,
    }
