"""add fraud registry findings and Review Flag assignee

Revision ID: f4a7c2e9b310
Revises: b6f1a4c0e923
Create Date: 2026-11-29 16:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f4a7c2e9b310"
down_revision: Union[str, None] = "b6f1a4c0e923"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("review_flags", schema=None) as batch_op:
        batch_op.add_column(sa.Column("assignee_user_id", sa.String(length=36), nullable=True))
        batch_op.create_foreign_key("fk_review_flags_assignee_user", "users", ["assignee_user_id"], ["id"])
        batch_op.create_index("ix_review_flags_assignee_state", ["assignee_user_id", "state"], unique=False)
    op.execute(
        "UPDATE review_flags SET assignee_user_id = created_by "
        "WHERE assignee_user_id IS NULL AND created_by IN "
        "(SELECT id FROM users WHERE role IN ('REVIEWER', 'ADMIN'))"
    )
    op.create_table(
        "fraud_registry_findings",
        sa.Column("case_id", sa.String(length=36), nullable=False),
        sa.Column("subject_type", sa.Text(), nullable=False),
        sa.Column("subject_id", sa.Text(), nullable=False),
        sa.Column("finding", sa.Text(), nullable=False),
        sa.Column("evidence_references", sa.Text(), nullable=False),
        sa.Column("reviewer_user_id", sa.String(length=36), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.ForeignKeyConstraint(["case_id"], ["fraud_cases.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["reviewer_user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_registry_findings_case_active", "fraud_registry_findings", ["case_id", "active"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_registry_findings_case_active", table_name="fraud_registry_findings")
    op.drop_table("fraud_registry_findings")
    with op.batch_alter_table("review_flags", schema=None) as batch_op:
        batch_op.drop_index("ix_review_flags_assignee_state")
        batch_op.drop_constraint("fk_review_flags_assignee_user", type_="foreignkey")
        batch_op.drop_column("assignee_user_id")
