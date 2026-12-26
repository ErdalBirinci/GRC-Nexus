"""Add Phase 5 audits, findings and corrective actions.

Revision ID: 0016_audits_actions
Revises: 0015_documents
Create Date: 2026-12-26
"""

import uuid
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0016_audits_actions"
down_revision: str | None = "0015_documents"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NEW_PERMISSIONS = (
    ("audit_program.read", "View audits, control tests and findings."),
    ("audit_program.manage", "Plan audits, record tests and manage findings."),
    ("finding.close", "Close or reopen findings after closure review."),
    ("action.read", "View corrective actions and the action center."),
    ("action.manage", "Create corrective actions, update progress and add evidence."),
)

AUDIT_TYPES = "'internal', 'external', 'supplier', 'certification'"
AUDIT_STATUSES = "'planned', 'in_progress', 'completed', 'cancelled'"
AUDIT_CONTROL_STATUSES = "'not_tested', 'in_progress', 'passed', 'failed', 'not_applicable'"
AUDIT_TEST_RESULTS = "'not_tested', 'pass', 'fail', 'partial'"
FINDING_SEVERITIES = "'low', 'medium', 'high', 'critical'"
FINDING_STATUSES = "'open', 'in_progress', 'ready_for_closure', 'closed'"
ACTION_PRIORITIES = "'low', 'medium', 'high', 'critical'"
ACTION_STATUSES = "'open', 'in_progress', 'blocked', 'completed', 'cancelled'"
ACTION_SOURCE_TYPES = "'finding', 'manual'"

_DISABLE_GRANT_RLS = """
DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        JOIN pg_roles r ON r.oid = c.relowner
        WHERE n.nspname = 'public' AND c.relname = 'roles' AND r.rolname = current_user
    ) THEN
        ALTER TABLE public.roles NO FORCE ROW LEVEL SECURITY;
    END IF;
    IF EXISTS (
        SELECT 1 FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        JOIN pg_roles r ON r.oid = c.relowner
        WHERE n.nspname = 'public' AND c.relname = 'role_permissions'
          AND r.rolname = current_user
    ) THEN
        ALTER TABLE public.role_permissions NO FORCE ROW LEVEL SECURITY;
    END IF;
END
$$;
"""

_ENABLE_GRANT_RLS = """
DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        JOIN pg_roles r ON r.oid = c.relowner
        WHERE n.nspname = 'public' AND c.relname = 'roles' AND r.rolname = current_user
    ) THEN
        ALTER TABLE public.roles FORCE ROW LEVEL SECURITY;
    END IF;
    IF EXISTS (
        SELECT 1 FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        JOIN pg_roles r ON r.oid = c.relowner
        WHERE n.nspname = 'public' AND c.relname = 'role_permissions'
          AND r.rolname = current_user
    ) THEN
        ALTER TABLE public.role_permissions FORCE ROW LEVEL SECURITY;
    END IF;
END
$$;
"""


def upgrade() -> None:
    permissions = sa.table(
        "permissions",
        sa.column("id", sa.Uuid()),
        sa.column("code", sa.String()),
        sa.column("description", sa.String()),
    )
    op.bulk_insert(
        permissions,
        [
            {
                "id": uuid.uuid5(uuid.NAMESPACE_URL, f"grc-nexus:permission:{code}"),
                "code": code,
                "description": description,
            }
            for code, description in NEW_PERMISSIONS
        ],
    )

    op.create_table(
        "audits",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("audit_code", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("audit_type", sa.String(length=20), nullable=False),
        sa.Column("scope", sa.Text(), nullable=False),
        sa.Column("criteria", sa.Text(), nullable=False),
        sa.Column("lead_auditor_membership_id", sa.Uuid(), nullable=False),
        sa.Column("planned_start", sa.Date(), nullable=False),
        sa.Column("planned_end", sa.Date(), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="planned", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("audit_code ~ '^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$'", name="code_format"),
        sa.CheckConstraint("title <> ''", name="title_not_blank"),
        sa.CheckConstraint(f"audit_type IN ({AUDIT_TYPES})", name="type_valid"),
        sa.CheckConstraint(f"status IN ({AUDIT_STATUSES})", name="status_valid"),
        sa.CheckConstraint("planned_end >= planned_start", name="planned_dates_valid"),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["organizations.id"], name="fk_audits_tenant_id", ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "lead_auditor_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_audits_tenant_lead_auditor",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_audits"),
        sa.UniqueConstraint("tenant_id", "audit_code", name="uq_audits_tenant_code"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_audits_tenant_id_id"),
    )
    op.create_index("ix_audits_tenant_status", "audits", ["tenant_id", "status"])
    op.create_index(
        "ix_audits_tenant_lead_auditor", "audits", ["tenant_id", "lead_auditor_membership_id"]
    )

    op.create_table(
        "audit_controls",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("audit_id", sa.Uuid(), nullable=False),
        sa.Column("control_id", sa.Uuid(), nullable=False),
        sa.Column("test_status", sa.String(length=20), server_default="not_tested", nullable=False),
        sa.Column("notes", sa.String(length=1000), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(f"test_status IN ({AUDIT_CONTROL_STATUSES})", name="test_status_valid"),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            name="fk_audit_controls_tenant_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "audit_id"],
            ["audits.tenant_id", "audits.id"],
            name="fk_audit_controls_tenant_audit",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "control_id"],
            ["controls.tenant_id", "controls.id"],
            name="fk_audit_controls_tenant_control",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_audit_controls"),
        sa.UniqueConstraint(
            "tenant_id", "audit_id", "control_id", name="uq_audit_controls_audit_control"
        ),
    )
    op.create_index("ix_audit_controls_audit_id", "audit_controls", ["audit_id"])
    op.create_index("ix_audit_controls_control_id", "audit_controls", ["control_id"])

    op.create_table(
        "audit_tests",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("audit_id", sa.Uuid(), nullable=False),
        sa.Column("control_id", sa.Uuid(), nullable=False),
        sa.Column("test_objective", sa.Text(), nullable=False),
        sa.Column("test_procedure", sa.Text(), nullable=False),
        sa.Column("result", sa.String(length=20), server_default="not_tested", nullable=False),
        sa.Column("tested_by_membership_id", sa.Uuid(), nullable=True),
        sa.Column("tested_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("evidence_id", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(f"result IN ({AUDIT_TEST_RESULTS})", name="result_valid"),
        sa.CheckConstraint(
            "(result = 'not_tested') = (tested_at IS NULL)", name="tested_time_pair_valid"
        ),
        sa.CheckConstraint(
            "(tested_at IS NULL) = (tested_by_membership_id IS NULL)", name="tested_by_pair_valid"
        ),
        sa.CheckConstraint("test_objective <> ''", name="objective_not_blank"),
        sa.CheckConstraint("test_procedure <> ''", name="procedure_not_blank"),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            name="fk_audit_tests_tenant_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "audit_id"],
            ["audits.tenant_id", "audits.id"],
            name="fk_audit_tests_tenant_audit",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "control_id"],
            ["controls.tenant_id", "controls.id"],
            name="fk_audit_tests_tenant_control",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "tested_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_audit_tests_tenant_tester",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "evidence_id"],
            ["evidence_items.tenant_id", "evidence_items.id"],
            name="fk_audit_tests_tenant_evidence",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_audit_tests"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_audit_tests_tenant_id_id"),
    )
    op.create_index("ix_audit_tests_audit_id", "audit_tests", ["audit_id"])
    op.create_index("ix_audit_tests_control_id", "audit_tests", ["control_id"])
    op.create_index("ix_audit_tests_evidence_id", "audit_tests", ["evidence_id"])

    op.create_table(
        "findings",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("finding_code", sa.String(length=64), nullable=False),
        sa.Column("audit_id", sa.Uuid(), nullable=False),
        sa.Column("control_id", sa.Uuid(), nullable=True),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("severity", sa.String(length=20), nullable=False),
        sa.Column("root_cause", sa.Text(), nullable=True),
        sa.Column("owner_membership_id", sa.Uuid(), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(length=24), server_default="open", nullable=False),
        sa.Column("closure_notes", sa.Text(), nullable=True),
        sa.Column("closed_by_membership_id", sa.Uuid(), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "finding_code ~ '^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$'", name="code_format"
        ),
        sa.CheckConstraint("title <> ''", name="title_not_blank"),
        sa.CheckConstraint(f"severity IN ({FINDING_SEVERITIES})", name="severity_valid"),
        sa.CheckConstraint(f"status IN ({FINDING_STATUSES})", name="status_valid"),
        sa.CheckConstraint(
            "(status = 'closed') = (closed_at IS NOT NULL)", name="closed_time_pair_valid"
        ),
        sa.CheckConstraint(
            "(closed_at IS NULL) = (closed_by_membership_id IS NULL)", name="closed_by_pair_valid"
        ),
        sa.CheckConstraint(
            "status <> 'closed' OR (closure_notes IS NOT NULL AND btrim(closure_notes) <> '')",
            name="closure_notes_required",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["organizations.id"], name="fk_findings_tenant_id", ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "audit_id"],
            ["audits.tenant_id", "audits.id"],
            name="fk_findings_tenant_audit",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "control_id"],
            ["controls.tenant_id", "controls.id"],
            name="fk_findings_tenant_control",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "owner_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_findings_tenant_owner",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "closed_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_findings_tenant_closed_by",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_findings"),
        sa.UniqueConstraint("tenant_id", "finding_code", name="uq_findings_tenant_code"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_findings_tenant_id_id"),
    )
    op.create_index("ix_findings_tenant_status", "findings", ["tenant_id", "status"])
    op.create_index("ix_findings_tenant_owner", "findings", ["tenant_id", "owner_membership_id"])
    op.create_index("ix_findings_tenant_due", "findings", ["tenant_id", "due_date"])
    op.create_index("ix_findings_audit_id", "findings", ["audit_id"])

    op.create_table(
        "actions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("action_code", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("source_type", sa.String(length=20), server_default="manual", nullable=False),
        sa.Column("finding_id", sa.Uuid(), nullable=True),
        sa.Column("owner_membership_id", sa.Uuid(), nullable=False),
        sa.Column("priority", sa.String(length=20), server_default="medium", nullable=False),
        sa.Column("status", sa.String(length=20), server_default="open", nullable=False),
        sa.Column("progress_percent", sa.Integer(), server_default="0", nullable=False),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("action_code ~ '^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$'", name="code_format"),
        sa.CheckConstraint("title <> ''", name="title_not_blank"),
        sa.CheckConstraint(f"source_type IN ({ACTION_SOURCE_TYPES})", name="source_type_valid"),
        sa.CheckConstraint(
            "(source_type = 'finding') = (finding_id IS NOT NULL)", name="finding_source_pair_valid"
        ),
        sa.CheckConstraint(f"priority IN ({ACTION_PRIORITIES})", name="priority_valid"),
        sa.CheckConstraint(f"status IN ({ACTION_STATUSES})", name="status_valid"),
        sa.CheckConstraint("progress_percent BETWEEN 0 AND 100", name="progress_valid"),
        sa.CheckConstraint(
            "(status = 'completed') = (completed_at IS NOT NULL)", name="completed_time_pair_valid"
        ),
        sa.CheckConstraint(
            "status <> 'completed' OR progress_percent = 100", name="completed_progress_valid"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["organizations.id"], name="fk_actions_tenant_id", ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "finding_id"],
            ["findings.tenant_id", "findings.id"],
            name="fk_actions_tenant_finding",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "owner_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_actions_tenant_owner",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_actions"),
        sa.UniqueConstraint("tenant_id", "action_code", name="uq_actions_tenant_code"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_actions_tenant_id_id"),
    )
    op.create_index("ix_actions_tenant_status", "actions", ["tenant_id", "status"])
    op.create_index("ix_actions_tenant_owner", "actions", ["tenant_id", "owner_membership_id"])
    op.create_index("ix_actions_tenant_due", "actions", ["tenant_id", "due_date"])
    op.create_index("ix_actions_finding_id", "actions", ["finding_id"])

    op.create_table(
        "action_comments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("action_id", sa.Uuid(), nullable=False),
        sa.Column("author_membership_id", sa.Uuid(), nullable=False),
        sa.Column("comment", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("btrim(comment) <> ''", name="comment_not_blank"),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            name="fk_action_comments_tenant_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "action_id"],
            ["actions.tenant_id", "actions.id"],
            name="fk_action_comments_tenant_action",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "author_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_action_comments_tenant_author",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_action_comments"),
    )
    op.create_index(
        "ix_action_comments_action_created", "action_comments", ["action_id", "created_at"]
    )

    op.create_table(
        "action_evidence_links",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("action_id", sa.Uuid(), nullable=False),
        sa.Column("evidence_id", sa.Uuid(), nullable=False),
        sa.Column("linked_by_membership_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            name="fk_action_evidence_links_tenant_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "action_id"],
            ["actions.tenant_id", "actions.id"],
            name="fk_action_evidence_links_tenant_action",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "evidence_id"],
            ["evidence_items.tenant_id", "evidence_items.id"],
            name="fk_action_evidence_links_tenant_evidence",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "linked_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_action_evidence_links_tenant_linked_by",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_action_evidence_links"),
        sa.UniqueConstraint(
            "tenant_id", "action_id", "evidence_id", name="uq_action_evidence_links"
        ),
    )
    op.create_index("ix_action_evidence_links_action_id", "action_evidence_links", ["action_id"])

    tenant_tables = (
        "audits",
        "audit_controls",
        "audit_tests",
        "findings",
        "actions",
        "action_comments",
        "action_evidence_links",
    )
    for table in tenant_tables:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"""
            CREATE POLICY tenant_isolation ON {table}
            USING (tenant_id = app_current_tenant_id())
            WITH CHECK (tenant_id = app_current_tenant_id())
            """
        )

    grants = {
        "Organization Administrator": (
            "audit_program.read",
            "audit_program.manage",
            "finding.close",
            "action.read",
            "action.manage",
        ),
        "Auditor": (
            "audit_program.read",
            "audit_program.manage",
            "finding.close",
            "action.read",
        ),
        "Member": ("action.read", "action.manage"),
    }
    op.execute(_DISABLE_GRANT_RLS)
    for role_name, codes in grants.items():
        for code in codes:
            op.execute(
                sa.text(
                    """
                    INSERT INTO role_permissions (role_id, permission_id, tenant_id)
                    SELECT r.id, p.id, r.tenant_id
                    FROM roles r
                    CROSS JOIN permissions p
                    WHERE r.name = :role_name AND p.code = :code
                    ON CONFLICT DO NOTHING
                    """
                ).bindparams(role_name=role_name, code=code)
            )
    op.execute(_ENABLE_GRANT_RLS)


def downgrade() -> None:
    codes = [code for code, _ in NEW_PERMISSIONS]
    connection = op.get_bind()
    connection.execute(sa.text(_DISABLE_GRANT_RLS))
    connection.execute(
        sa.text(
            "DELETE FROM role_permissions WHERE permission_id IN "
            "(SELECT id FROM permissions WHERE code IN :codes)"
        ).bindparams(sa.bindparam("codes", expanding=True)),
        {"codes": codes},
    )
    connection.execute(sa.text(_ENABLE_GRANT_RLS))
    connection.execute(
        sa.text("DELETE FROM permissions WHERE code IN :codes").bindparams(
            sa.bindparam("codes", expanding=True)
        ),
        {"codes": codes},
    )

    for table in (
        "action_evidence_links",
        "action_comments",
        "actions",
        "findings",
        "audit_tests",
        "audit_controls",
        "audits",
    ):
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
    op.drop_index("ix_action_evidence_links_action_id", table_name="action_evidence_links")
    op.drop_table("action_evidence_links")
    op.drop_index("ix_action_comments_action_created", table_name="action_comments")
    op.drop_table("action_comments")
    op.drop_index("ix_actions_finding_id", table_name="actions")
    op.drop_index("ix_actions_tenant_due", table_name="actions")
    op.drop_index("ix_actions_tenant_owner", table_name="actions")
    op.drop_index("ix_actions_tenant_status", table_name="actions")
    op.drop_table("actions")
    op.drop_index("ix_findings_audit_id", table_name="findings")
    op.drop_index("ix_findings_tenant_due", table_name="findings")
    op.drop_index("ix_findings_tenant_owner", table_name="findings")
    op.drop_index("ix_findings_tenant_status", table_name="findings")
    op.drop_table("findings")
    op.drop_index("ix_audit_tests_evidence_id", table_name="audit_tests")
    op.drop_index("ix_audit_tests_control_id", table_name="audit_tests")
    op.drop_index("ix_audit_tests_audit_id", table_name="audit_tests")
    op.drop_table("audit_tests")
    op.drop_index("ix_audit_controls_control_id", table_name="audit_controls")
    op.drop_index("ix_audit_controls_audit_id", table_name="audit_controls")
    op.drop_table("audit_controls")
    op.drop_index("ix_audits_tenant_lead_auditor", table_name="audits")
    op.drop_index("ix_audits_tenant_status", table_name="audits")
    op.drop_table("audits")
