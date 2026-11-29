"""PA requirement lists, loaded from data/pa-requirements/ by the registry sync (design §11).

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "pa_requirement_sets",
        sa.Column("plan_id", sa.String(), primary_key=True),
        sa.Column("document_id", sa.String(), nullable=True),
        sa.Column("file_path", sa.String(), nullable=False),
        sa.Column("file_sha256", sa.String(64), nullable=False),
        sa.Column("bundle", sa.String(), nullable=True),
        sa.Column("status", sa.String(), nullable=False),
    )
    op.create_table(
        "pa_requirement_rules",
        sa.Column(
            "plan_id",
            sa.String(),
            sa.ForeignKey("pa_requirement_sets.plan_id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("seq", sa.Integer(), primary_key=True),
        sa.Column("matcher", sa.String(), nullable=False),
        sa.Column("required", sa.Boolean(), nullable=False),
        sa.Column("confidence", sa.String(), nullable=False),
        sa.Column("section", sa.Text(), nullable=False),
        sa.Column("page", sa.Integer(), nullable=True),
        sa.Column("quote", sa.Text(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("pa_requirement_rules")
    op.drop_table("pa_requirement_sets")
