"""Cases, events, jobs and the audit trail (design §11).

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NOW = sa.text("now()")


def upgrade() -> None:
    op.create_table(
        "cases",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("event_id", sa.String(), nullable=False, unique=True),
        sa.Column("patient_id", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("payer", sa.String(), nullable=True),
        sa.Column("plan_id", sa.String(), nullable=True),
        sa.Column("member_id", sa.String(), nullable=True),
        sa.Column("plan_in_program", sa.Boolean(), nullable=True),
        sa.Column("ordered_on", sa.Date(), nullable=False),
        sa.Column("confidence_level", sa.String(), nullable=True),
        sa.Column("confidence_score", sa.Float(), nullable=True),
        sa.Column("reasons", JSONB(), nullable=False, server_default="[]"),
        sa.Column(
            "used_unreviewed_criteria", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
        sa.Column("unconfirmed_stand_ins", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
    )
    op.create_table(
        "ehr_events",
        sa.Column("event_id", sa.String(), primary_key=True),  # idempotency key (G13)
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("patient_id", sa.String(), nullable=False),
        sa.Column("payload", JSONB(), nullable=False),
        sa.Column("case_id", sa.String(), sa.ForeignKey("cases.id"), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
    )
    op.create_table(
        "jobs",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("case_id", sa.String(), sa.ForeignKey("cases.id"), nullable=False),
        sa.Column("status", sa.String(), nullable=False),  # queued | running | done | failed
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("locked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
    )
    op.create_index("ix_jobs_status", "jobs", ["status", "id"])
    op.create_table(
        "case_drugs",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "case_id", sa.String(), sa.ForeignKey("cases.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("drug_id", sa.String(), nullable=False),
        sa.Column("hcpcs", sa.String(), nullable=False),
        sa.Column("product", sa.String(), nullable=False),
        sa.Column("role", sa.String(), nullable=False),
        sa.Column("pa_required", sa.Boolean(), nullable=True),
        sa.Column("pa_basis", sa.String(), nullable=True),
        sa.Column("pa_confidence", sa.String(), nullable=True),
        sa.Column("pa_citation", JSONB(), nullable=True),
        sa.Column("bundle", sa.String(), nullable=True),
        sa.Column("outcome", sa.String(), nullable=True),
        sa.Column("confidence_level", sa.String(), nullable=True),
        sa.Column("confidence_score", sa.Float(), nullable=True),
        sa.Column("confidence_reasons", JSONB(), nullable=False, server_default="[]"),
        sa.Column("notes", JSONB(), nullable=False, server_default="[]"),
        sa.Column("policy_id", sa.String(), nullable=True),
        sa.Column("criteria_sha256", sa.String(64), nullable=True),
        sa.Column("unreviewed_criteria", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_table(
        "criterion_results",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "case_drug_id",
            sa.Integer(),
            sa.ForeignKey("case_drugs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("criterion_id", sa.String(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),  # criterion | exclusion | product
        sa.Column("criterion_text", sa.Text(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("verified", sa.Boolean(), nullable=False),
        sa.Column("structured_evidence", sa.Boolean(), nullable=False),
        sa.Column("policy_citation", JSONB(), nullable=True),
        sa.Column("chart_citations", JSONB(), nullable=False, server_default="[]"),
        sa.Column("reasons", sa.Text(), nullable=False, server_default=""),
        sa.Column("verification_note", sa.Text(), nullable=False, server_default=""),
        sa.Column("caution", sa.Text(), nullable=True),  # the reviewer's note on the criterion
        sa.Column("nccn_confirmed_by", sa.String(), nullable=True),
        sa.Column("nccn_confirmed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_table(
        "case_transitions",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "case_id", sa.String(), sa.ForeignKey("cases.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("from_status", sa.String(), nullable=True),
        sa.Column("to_status", sa.String(), nullable=False),
        sa.Column("actor", sa.String(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "agent_steps",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "case_id", sa.String(), sa.ForeignKey("cases.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("node", sa.String(), nullable=False),
        sa.Column("inputs", JSONB(), nullable=False, server_default="{}"),
        sa.Column("output", JSONB(), nullable=False, server_default="{}"),
        sa.Column("provider", sa.String(), nullable=True),
        sa.Column("model", sa.String(), nullable=True),
        sa.Column("prompt_id", sa.String(), nullable=True),
        sa.Column("prompt_version", sa.Integer(), nullable=True),
        sa.Column("raw_output", sa.Text(), nullable=True),
        sa.Column("validation", sa.String(), nullable=True),
        sa.Column("confidence", sa.String(), nullable=True),
        sa.Column("score", sa.Float(), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("retrieved_chunk_ids", JSONB(), nullable=False, server_default="[]"),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
    )
    op.create_table(
        "outbox",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "case_id", sa.String(), sa.ForeignKey("cases.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("recipient", sa.String(), nullable=False),
        sa.Column("drug_id", sa.String(), nullable=False),
        sa.Column("subject", sa.Text(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),  # draft | sent
        sa.Column("generated_by", sa.String(), nullable=False),
        sa.Column("sent_by", sa.String(), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
    )


def downgrade() -> None:
    for table in (
        "outbox",
        "agent_steps",
        "case_transitions",
        "criterion_results",
        "case_drugs",
        "jobs",
        "ehr_events",
        "cases",
    ):
        op.drop_table(table)
