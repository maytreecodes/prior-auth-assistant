"""Coverage registry and policy chunks (design §11).

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects.postgresql import TSVECTOR

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "payers",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.create_table(
        "plans",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("payer_id", sa.String(), sa.ForeignKey("payers.id"), nullable=False),
        sa.Column("plan_type", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("supported", sa.Boolean(), nullable=False),
    )
    op.create_table(
        "drugs",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("drug_class", sa.String(), nullable=False),
        sa.Column("role", sa.String(), nullable=False),
        sa.Column("supported", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.create_table(
        "drug_codes",
        sa.Column("hcpcs", sa.String(), primary_key=True),
        sa.Column("drug_id", sa.String(), sa.ForeignKey("drugs.id"), nullable=False),
        sa.Column("product_name", sa.String(), nullable=False),
        sa.Column("biosimilar", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("branded", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_table(
        "policy_documents",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("payer_id", sa.String(), sa.ForeignKey("payers.id"), nullable=True),
        sa.Column("doc_type", sa.String(), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("version", sa.String(), nullable=True),
        sa.Column("url", sa.String(), nullable=True),
        sa.Column("retrieved", sa.String(), nullable=True),
        sa.Column("sha256", sa.String(64), nullable=True),
        sa.Column("local_file", sa.String(), nullable=False),
        sa.Column("format", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_table(
        "policy_coverage",
        sa.Column("plan_id", sa.String(), sa.ForeignKey("plans.id"), primary_key=True),
        sa.Column("drug_id", sa.String(), sa.ForeignKey("drugs.id"), primary_key=True),
        sa.Column("document_id", sa.String(), sa.ForeignKey("policy_documents.id"), nullable=False),
    )
    op.create_table(
        "criteria_sets",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("document_id", sa.String(), sa.ForeignKey("policy_documents.id"), nullable=True),
        sa.Column("file_path", sa.String(), nullable=False),
        sa.Column("file_sha256", sa.String(64), nullable=False),
        sa.Column("reviewed_by", sa.String(), nullable=True),
        sa.Column("reviewed_on", sa.String(), nullable=True),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("unreviewed", sa.Boolean(), nullable=False),
    )
    op.create_table(
        "policy_chunks",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column(
            "document_id",
            sa.String(),
            sa.ForeignKey("policy_documents.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("section", sa.Text(), nullable=False),
        sa.Column("page", sa.Integer(), nullable=True),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("embedding", Vector(384), nullable=False),
        sa.Column(
            "tsv",
            TSVECTOR(),
            sa.Computed("to_tsvector('english', text)", persisted=True),
        ),
    )
    op.create_index("ix_policy_chunks_document", "policy_chunks", ["document_id"])
    op.create_index("ix_policy_chunks_tsv", "policy_chunks", ["tsv"], postgresql_using="gin")
    op.create_index(
        "ix_policy_chunks_embedding",
        "policy_chunks",
        ["embedding"],
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )


def downgrade() -> None:
    for table in (
        "policy_chunks",
        "criteria_sets",
        "policy_coverage",
        "policy_documents",
        "drug_codes",
        "drugs",
        "plans",
        "payers",
    ):
        op.drop_table(table)
