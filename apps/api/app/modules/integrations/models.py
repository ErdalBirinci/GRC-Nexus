"""Integration Hub persistence models."""

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base import Base

INTEGRATION_STATUSES = "'active', 'inactive'"
TEST_STATUSES = "'never', 'passed', 'failed', 'simulated'"
SYNC_STATUSES = "'never', 'completed', 'failed'"
RUN_TRIGGERS = "'manual', 'scheduled'"
RUN_MODES = "'live', 'simulated'"
RUN_STATUSES = "'completed', 'failed'"


class Integration(Base):
    __tablename__ = "integrations"
    __table_args__ = (
        CheckConstraint("connector_key ~ '^[a-z0-9][a-z0-9-]{1,63}$'", name="connector_key_format"),
        CheckConstraint("name <> ''", name="name_not_blank"),
        CheckConstraint(f"status IN ({INTEGRATION_STATUSES})", name="status_valid"),
        CheckConstraint(f"last_test_status IN ({TEST_STATUSES})", name="last_test_status_valid"),
        CheckConstraint(f"last_sync_status IN ({SYNC_STATUSES})", name="last_sync_status_valid"),
        CheckConstraint(
            "sync_interval_minutes IS NULL OR "
            "(sync_interval_minutes >= 5 AND sync_interval_minutes <= 10080)",
            name="sync_interval_valid",
        ),
        CheckConstraint("jsonb_typeof(config) = 'object'", name="config_object"),
        CheckConstraint(
            "jsonb_typeof(credentials_fields) = 'array'", name="credentials_fields_array"
        ),
        CheckConstraint(
            "(credentials_ciphertext IS NULL) = (credentials_nonce IS NULL)",
            name="credentials_pair_valid",
        ),
        CheckConstraint(
            "(credentials_ciphertext IS NULL) = (jsonb_array_length(credentials_fields) = 0)",
            name="credentials_fields_match",
        ),
        CheckConstraint(
            "(credentials_ciphertext IS NULL) = (credentials_key_id IS NULL)",
            name="credentials_key_pair_valid",
        ),
        CheckConstraint(
            "oauth_authorized_at IS NULL OR credentials_ciphertext IS NOT NULL",
            name="oauth_authorized_requires_credentials",
        ),
        CheckConstraint(
            "(last_test_at IS NULL) = (last_test_status = 'never')",
            name="last_test_pair_valid",
        ),
        CheckConstraint(
            "(last_sync_at IS NULL) = (last_sync_status = 'never')",
            name="last_sync_pair_valid",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            ondelete="RESTRICT",
            name="fk_integrations_tenant_id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "created_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            ondelete="RESTRICT",
            name="fk_integrations_tenant_creator",
        ),
        UniqueConstraint("tenant_id", "name", name="uq_integrations_tenant_name"),
        UniqueConstraint("tenant_id", "id", name="uq_integrations_tenant_id_id"),
        Index("ix_integrations_tenant_status", "tenant_id", "status"),
        Index("ix_integrations_tenant_connector", "tenant_id", "connector_key"),
        Index("ix_integrations_tenant_creator", "tenant_id", "created_by_membership_id"),
        Index("ix_integrations_tenant_next_sync", "tenant_id", "next_sync_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    connector_key: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="active", server_default="active"
    )
    config: Mapped[dict[str, str]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    credentials_ciphertext: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    credentials_nonce: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    credentials_key_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    credentials_fields: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    last_test_status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="never", server_default="never"
    )
    last_test_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_test_message: Mapped[str | None] = mapped_column(String(300), nullable=True)
    last_sync_status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="never", server_default="never"
    )
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sync_interval_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    next_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    oauth_authorized_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_by_membership_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class IntegrationSyncRun(Base):
    __tablename__ = "integration_sync_runs"
    __table_args__ = (
        CheckConstraint(f"trigger IN ({RUN_TRIGGERS})", name="trigger_valid"),
        CheckConstraint(f"mode IN ({RUN_MODES})", name="mode_valid"),
        CheckConstraint(f"status IN ({RUN_STATUSES})", name="status_valid"),
        CheckConstraint("records_fetched >= 0", name="records_fetched_non_negative"),
        CheckConstraint("duration_ms >= 0", name="duration_ms_non_negative"),
        CheckConstraint("jsonb_typeof(summary) = 'object'", name="summary_object"),
        CheckConstraint("finished_at >= started_at", name="finished_after_started"),
        CheckConstraint(
            "(status = 'failed') = (error_message IS NOT NULL)", name="error_message_pair_valid"
        ),
        CheckConstraint(
            "(mode = 'simulated') = (summary ? 'simulated')", name="simulated_summary_marker"
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            ondelete="RESTRICT",
            name="fk_integration_sync_runs_tenant_id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "integration_id"],
            ["integrations.tenant_id", "integrations.id"],
            ondelete="CASCADE",
            name="fk_integration_sync_runs_tenant_integration",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "triggered_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            ondelete="RESTRICT",
            name="fk_integration_sync_runs_tenant_triggerer",
        ),
        UniqueConstraint("tenant_id", "id", name="uq_integration_sync_runs_tenant_id_id"),
        Index(
            "ix_integration_sync_runs_tenant_integration_started",
            "tenant_id",
            "integration_id",
            "started_at",
        ),
        Index(
            "ix_integration_sync_runs_tenant_triggerer",
            "tenant_id",
            "triggered_by_membership_id",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    integration_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    trigger: Mapped[str] = mapped_column(
        String(16), nullable=False, default="manual", server_default="manual"
    )
    mode: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    records_fetched: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    error_message: Mapped[str | None] = mapped_column(String(300), nullable=True)
    summary: Mapped[dict[str, object]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    triggered_by_membership_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)


class IntegrationOAuthState(Base):
    """Single-use OAuth authorization-code transaction bound to a browser cookie.

    This table is intentionally not tenant-RLS scoped: the public provider callback must look
    up the transaction by its hashed, unguessable state before tenant context is established.
    The row only holds a hashed state, an encrypted PKCE verifier and identifiers; no tokens
    or client secrets are stored here.
    """

    __tablename__ = "integration_oauth_states"
    __table_args__ = (
        CheckConstraint("state_hash ~ '^[0-9a-f]{64}$'", name="state_hash_format"),
        CheckConstraint("expires_at > created_at", name="expiry_after_creation"),
        CheckConstraint(
            "consumed_at IS NULL OR consumed_at >= created_at", name="consumed_after_creation"
        ),
        CheckConstraint("length(redirect_uri) > 0", name="redirect_uri_not_blank"),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            ondelete="CASCADE",
            name="fk_integration_oauth_states_tenant_id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "integration_id"],
            ["integrations.tenant_id", "integrations.id"],
            ondelete="CASCADE",
            name="fk_integration_oauth_states_tenant_integration",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "created_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            ondelete="CASCADE",
            name="fk_integration_oauth_states_tenant_creator",
        ),
        ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            ondelete="CASCADE",
            name="fk_integration_oauth_states_user_id",
        ),
        UniqueConstraint("state_hash", name="uq_integration_oauth_states_state_hash"),
        Index("ix_integration_oauth_states_expires_at", "expires_at"),
        Index("ix_integration_oauth_states_integration", "integration_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    integration_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    created_by_membership_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    state_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    code_verifier_ciphertext: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    code_verifier_nonce: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    code_verifier_key_id: Mapped[str] = mapped_column(String(32), nullable=False)
    redirect_uri: Mapped[str] = mapped_column(String(500), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
