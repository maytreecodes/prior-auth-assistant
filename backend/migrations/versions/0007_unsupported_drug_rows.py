"""Let a case store a row for a drug code the catalog doesn't support (Task 28 AC2).

`case_drugs.drug_id` becomes nullable: an unsupported code's row has no catalog drug. The
downgrade deletes those rows first (they hold no criterion results), then restores NOT NULL.
A downgraded case's stored reasons and audit text still name the deleted code.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column("case_drugs", "drug_id", existing_type=sa.String(), nullable=True)


def downgrade() -> None:
    op.execute("DELETE FROM case_drugs WHERE drug_id IS NULL")
    op.alter_column("case_drugs", "drug_id", existing_type=sa.String(), nullable=False)
