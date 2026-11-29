"""add in-app notifications and document-analysis consent support

Revision ID: b6f1a4c0e923
Revises: e7b4c1a9d620
Create Date: 2026-11-29 13:45:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b6f1a4c0e923"
down_revision: Union[str, None] = "e7b4c1a9d620"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "notifications",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("link", sa.Text(), nullable=False),
        sa.Column("event_type", sa.Text(), nullable=False),
        sa.Column("subject_id", sa.Text(), nullable=False),
        sa.Column("event_key", sa.Text(), nullable=False),
        sa.Column("read", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_notifications_user_created", "notifications", ["user_id", "created_at"], unique=False)
    with op.batch_alter_table("notifications", schema=None) as batch_op:
        batch_op.create_unique_constraint("uq_notifications_user_event_key", ["user_id", "event_key"])
    with op.batch_alter_table("consents", schema=None) as batch_op:
        batch_op.alter_column("offer_id", existing_type=sa.String(length=36), nullable=True)


def downgrade() -> None:
    with op.batch_alter_table("consents", schema=None) as batch_op:
        batch_op.alter_column("offer_id", existing_type=sa.String(length=36), nullable=False)
    with op.batch_alter_table("notifications", schema=None) as batch_op:
        batch_op.drop_constraint("uq_notifications_user_event_key", type_="unique")
    op.drop_index("ix_notifications_user_created", table_name="notifications")
    op.drop_table("notifications")
