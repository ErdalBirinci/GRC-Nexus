"""Add vendor risk questionnaires and answers.

Revision ID: 0038_vendor_questionnaires
Revises: 0037_action_closure_approval
Create Date: 2026-12-31
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0038_vendor_questionnaires"
down_revision: str | None = "0037_action_closure_approval"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "vendor_questionnaires",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("vendor_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("status", sa.String(length=16), server_default="draft", nullable=False),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("score", sa.Integer(), nullable=True),
        sa.Column("risk_rating", sa.String(length=20), nullable=True),
        sa.Column("created_by_membership_id", sa.Uuid(), nullable=False),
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
        sa.CheckConstraint("btrim(title) <> ''", name="title_not_blank"),
        sa.CheckConstraint("status IN ('draft', 'sent', 'completed')", name="status_valid"),
        sa.CheckConstraint(
            "risk_rating IS NULL OR risk_rating IN ('low', 'medium', 'high', 'critical')",
            name="risk_rating_valid",
        ),
        sa.CheckConstraint("score IS NULL OR (score >= 0 AND score <= 100)", name="score_range"),
        sa.CheckConstraint("(status = 'draft') = (sent_at IS NULL)", name="draft_not_sent"),
        sa.CheckConstraint(
            "(status = 'completed') = (completed_at IS NOT NULL)",
            name="completed_timestamp_valid",
        ),
        sa.CheckConstraint(
            "(completed_at IS NULL) = (score IS NULL)", name="score_matches_completion"
        ),
        sa.CheckConstraint(
            "(completed_at IS NULL) = (risk_rating IS NULL)", name="rating_matches_completion"
        ),
        sa.CheckConstraint(
            "completed_at IS NULL OR completed_at >= sent_at", name="completion_after_send"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            name="fk_vendor_questionnaires_tenant_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "vendor_id"],
            ["vendors.tenant_id", "vendors.id"],
            name="fk_vendor_questionnaires_tenant_vendor",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "created_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_vendor_questionnaires_tenant_creator",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_vendor_questionnaires"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_vendor_questionnaires_tenant_id_id"),
    )
    op.create_index(
        "ix_vendor_questionnaires_tenant_vendor",
        "vendor_questionnaires",
        ["tenant_id", "vendor_id"],
    )
    op.create_index(
        "ix_vendor_questionnaires_tenant_status",
        "vendor_questionnaires",
        ["tenant_id", "status"],
    )

    op.create_table(
        "vendor_questionnaire_answers",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("questionnaire_id", sa.Uuid(), nullable=False),
        sa.Column("question_code", sa.String(length=32), nullable=False),
        sa.Column("question_text", sa.String(length=500), nullable=False),
        sa.Column("answer", sa.String(length=20), nullable=False),
        sa.Column("score", sa.SmallInteger(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("btrim(question_text) <> ''", name="question_text_not_blank"),
        sa.CheckConstraint(
            "answer IN ('yes', 'partial', 'no', 'not_applicable')", name="answer_valid"
        ),
        sa.CheckConstraint(
            "(answer = 'not_applicable') = (score IS NULL)", name="score_matches_answer"
        ),
        sa.CheckConstraint("score IS NULL OR (score >= 0 AND score <= 2)", name="score_range"),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            name="fk_vendor_questionnaire_answers_tenant_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "questionnaire_id"],
            ["vendor_questionnaires.tenant_id", "vendor_questionnaires.id"],
            name="fk_vendor_questionnaire_answers_tenant_questionnaire",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_vendor_questionnaire_answers"),
        sa.UniqueConstraint(
            "tenant_id",
            "questionnaire_id",
            "question_code",
            name="uq_vendor_questionnaire_answers_question",
        ),
        sa.UniqueConstraint(
            "tenant_id", "id", name="uq_vendor_questionnaire_answers_tenant_id_id"
        ),
    )
    op.create_index(
        "ix_vendor_questionnaire_answers_tenant_questionnaire",
        "vendor_questionnaire_answers",
        ["tenant_id", "questionnaire_id"],
    )

    for table in ("vendor_questionnaires", "vendor_questionnaire_answers"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"""
            CREATE POLICY tenant_isolation ON {table}
            USING (tenant_id = app_current_tenant_id())
            WITH CHECK (tenant_id = app_current_tenant_id())
            """
        )


def downgrade() -> None:
    for table in ("vendor_questionnaire_answers", "vendor_questionnaires"):
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
    op.drop_index(
        "ix_vendor_questionnaire_answers_tenant_questionnaire",
        table_name="vendor_questionnaire_answers",
    )
    op.drop_table("vendor_questionnaire_answers")
    op.drop_index(
        "ix_vendor_questionnaires_tenant_status", table_name="vendor_questionnaires"
    )
    op.drop_index(
        "ix_vendor_questionnaires_tenant_vendor", table_name="vendor_questionnaires"
    )
    op.drop_table("vendor_questionnaires")
