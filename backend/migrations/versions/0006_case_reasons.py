"""Rewrite stored case reasons the way a run builds them since Task 23 (AC5).

Before Task 23 every drug note was copied, unlabelled, into the case's reasons. This removes
those copies and puts the labelled notes ("<product>: <note>") of the case's NEEDS_HUMAN_REVIEW
drugs where the first copy was, in drug order. Other entries keep their order. A case with no
copied note is left as it is, so a second run changes nothing. Data only: the drug rows and
the audit transitions are not touched. One SQL statement, so `alembic upgrade --sql` renders it.

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-30
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

REWRITE = """
WITH copied AS (
    SELECT DISTINCT cd.case_id, n.note
    FROM case_drugs cd
    CROSS JOIN LATERAL jsonb_array_elements_text(cd.notes) AS n(note)
),
items AS (
    SELECT c.id, r.val, r.ord, cp.note IS NOT NULL AS is_copy
    FROM cases c
    CROSS JOIN LATERAL jsonb_array_elements_text(c.reasons) WITH ORDINALITY AS r(val, ord)
    LEFT JOIN copied cp ON cp.case_id = c.id AND cp.note = r.val
),
firsts AS (
    SELECT id, min(ord) AS first FROM items WHERE is_copy GROUP BY id
),
-- Sort keys: k1 = position in the old list (labelled notes take the first copy's position),
-- k2 = drug row id (drug order), k3 = the note's position within its drug.
entries AS (
    SELECT i.id, i.val, i.ord AS k1, 0::bigint AS k2, 0::bigint AS k3
    FROM items i WHERE NOT i.is_copy
    UNION ALL
    SELECT cd.case_id, cd.product || ': ' || n.note, f.first, cd.id::bigint, n.ord
    FROM case_drugs cd
    JOIN firsts f ON f.id = cd.case_id
    CROSS JOIN LATERAL jsonb_array_elements_text(cd.notes) WITH ORDINALITY AS n(note, ord)
    WHERE cd.outcome = 'NEEDS_HUMAN_REVIEW'
),
rebuilt AS (
    SELECT f.id,
           COALESCE(
               jsonb_agg(e.val ORDER BY e.k1, e.k2, e.k3) FILTER (WHERE e.val IS NOT NULL),
               '[]'::jsonb
           ) AS reasons
    FROM firsts f
    LEFT JOIN entries e ON e.id = f.id
    GROUP BY f.id
)
UPDATE cases c SET reasons = r.reasons FROM rebuilt r WHERE c.id = r.id
"""


def upgrade() -> None:
    op.execute(REWRITE)


def downgrade() -> None:
    """No-op: the old unlabelled text is still in each case's audit transitions."""
