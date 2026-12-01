"""Store the policy version each criteria set was reviewed against (Task 35 AC4).

`criteria_sets.policy_version` is filled by the registry sync from the criteria file, so the
coverage screen can mark a plan × drug whose policy has changed since its rules were reviewed.
Existing rows get it on the next sync.

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("criteria_sets", sa.Column("policy_version", sa.String(), nullable=True))


def downgrade() -> None:
    op.drop_column("criteria_sets", "policy_version")
