"""`drug_id` means the catalog drug ID everywhere, or null (Task 34 AC3).

- `outbox.drug_id` becomes nullable and `outbox.codes` (jsonb list, default `[]`) is added.
  A drift alert is about the regimen, not one drug: its `drug_id` becomes null and the codes it
  held, comma-joined, move to `codes` (the old placeholder `regimen` → `[]`).
- Seeded `case_drugs` rows stored the lower-cased product name; they get the catalog drug of
  their code (`drug_codes`), or null when the code isn't there.

The downgrade restores the old values: drift alerts get the comma-joined codes (or `regimen`),
seeded rows `lower(product)`.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column("outbox", "drug_id", existing_type=sa.String(), nullable=True)
    op.add_column(
        "outbox",
        sa.Column("codes", JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
    )
    op.execute(
        "UPDATE outbox SET codes = CASE WHEN drug_id IS NULL OR drug_id IN ('', 'regimen')"
        " THEN '[]'::jsonb ELSE to_jsonb(string_to_array(drug_id, ',')) END, drug_id = NULL"
        " WHERE kind = 'drift_alert'"
    )
    op.execute(
        "UPDATE case_drugs cd SET drug_id = (SELECT dc.drug_id FROM drug_codes dc"
        " WHERE dc.hcpcs = cd.hcpcs) WHERE cd.role = 'seeded'"
    )


def downgrade() -> None:
    op.execute("UPDATE case_drugs SET drug_id = lower(product) WHERE role = 'seeded'")
    op.execute(
        "UPDATE outbox SET drug_id = COALESCE(NULLIF((SELECT string_agg(c, ',' ORDER BY n)"
        " FROM jsonb_array_elements_text(codes) WITH ORDINALITY AS t(c, n)), ''), 'regimen')"
        " WHERE kind = 'drift_alert'"
    )
    op.drop_column("outbox", "codes")
    op.alter_column("outbox", "drug_id", existing_type=sa.String(), nullable=False)
