"""add notification, membership and extraction contract columns

Revision ID: e7b4c1a9d620
Revises: d61165093241
Create Date: 2026-11-29 13:38:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e7b4c1a9d620"
down_revision: Union[str, None] = "d61165093241"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("fraud_cases", sa.Column("notified_at", sa.Text(), nullable=True))
    op.create_index(
        "ix_memberships_one_active_company",
        "company_memberships",
        ["user_id"],
        unique=True,
        sqlite_where=sa.text("is_active = 1"),
        postgresql_where=sa.text("is_active = true"),
    )
    with op.batch_alter_table("offer_extracted_fields", schema=None) as batch_op:
        batch_op.alter_column("offer_id", existing_type=sa.String(length=36), nullable=True)


def downgrade() -> None:
    with op.batch_alter_table("offer_extracted_fields", schema=None) as batch_op:
        batch_op.alter_column("offer_id", existing_type=sa.String(length=36), nullable=False)
    op.drop_index("ix_memberships_one_active_company", table_name="company_memberships")
    op.drop_column("fraud_cases", "notified_at")
