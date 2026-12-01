"""Registry and policy-chunk tables (design §11). Case tables arrive in Task 8."""

from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Boolean,
    Computed,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

EMBEDDING_DIM = 384


class Payer(Base):
    __tablename__ = "payers"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(String)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Plan(Base):
    __tablename__ = "plans"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    payer_id: Mapped[str] = mapped_column(ForeignKey("payers.id"))
    plan_type: Mapped[str] = mapped_column(String)
    name: Mapped[str] = mapped_column(String)
    supported: Mapped[bool] = mapped_column(Boolean)


class Drug(Base):
    __tablename__ = "drugs"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    drug_class: Mapped[str] = mapped_column(String)
    role: Mapped[str] = mapped_column(String)
    supported: Mapped[bool] = mapped_column(Boolean, default=True)


class DrugCode(Base):
    __tablename__ = "drug_codes"
    hcpcs: Mapped[str] = mapped_column(String, primary_key=True)
    drug_id: Mapped[str] = mapped_column(ForeignKey("drugs.id"))
    product_name: Mapped[str] = mapped_column(String)
    biosimilar: Mapped[bool] = mapped_column(Boolean, default=False)
    branded: Mapped[bool] = mapped_column(Boolean, default=False)


class PolicyDocument(Base):
    """The source register in the database: one row per public document."""

    __tablename__ = "policy_documents"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    payer_id: Mapped[str | None] = mapped_column(ForeignKey("payers.id"), nullable=True)
    doc_type: Mapped[str] = mapped_column(String)
    title: Mapped[str] = mapped_column(String)
    version: Mapped[str | None] = mapped_column(String, nullable=True)
    url: Mapped[str | None] = mapped_column(String, nullable=True)
    retrieved: Mapped[str | None] = mapped_column(String, nullable=True)
    sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    local_file: Mapped[str] = mapped_column(String)
    format: Mapped[str] = mapped_column(String)
    # current | missing | hash_mismatch | not_registered | superseded
    status: Mapped[str] = mapped_column(String)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class PolicyCoverage(Base):
    __tablename__ = "policy_coverage"
    plan_id: Mapped[str] = mapped_column(ForeignKey("plans.id"), primary_key=True)
    drug_id: Mapped[str] = mapped_column(ForeignKey("drugs.id"), primary_key=True)
    document_id: Mapped[str] = mapped_column(ForeignKey("policy_documents.id"))


class CriteriaSet(Base):
    __tablename__ = "criteria_sets"
    id: Mapped[str] = mapped_column(String, primary_key=True)  # the criteria file's policy_id
    document_id: Mapped[str | None] = mapped_column(
        ForeignKey("policy_documents.id"), nullable=True
    )
    file_path: Mapped[str] = mapped_column(String)
    file_sha256: Mapped[str] = mapped_column(String(64))
    reviewed_by: Mapped[str | None] = mapped_column(String, nullable=True)
    reviewed_on: Mapped[str | None] = mapped_column(String, nullable=True)
    # The policy version the rules were reviewed against (Task 35: compared on the coverage screen)
    policy_version: Mapped[str | None] = mapped_column(String, nullable=True)
    status: Mapped[str] = mapped_column(String)
    active: Mapped[bool] = mapped_column(Boolean)
    unreviewed: Mapped[bool] = mapped_column(Boolean)


class PolicyChunk(Base):
    __tablename__ = "policy_chunks"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    document_id: Mapped[str] = mapped_column(ForeignKey("policy_documents.id", ondelete="CASCADE"))
    section: Mapped[str] = mapped_column(Text)
    page: Mapped[int | None] = mapped_column(Integer, nullable=True)
    seq: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_DIM))
    tsv: Mapped[str] = mapped_column(
        TSVECTOR, Computed("to_tsvector('english', text)", persisted=True)
    )

    __table_args__ = (
        Index("ix_policy_chunks_document", "document_id"),
        Index("ix_policy_chunks_tsv", "tsv", postgresql_using="gin"),
        Index(
            "ix_policy_chunks_embedding",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )


class PaRequirementSet(Base):
    """One plan's PA list file. `status` is `active` only if every quote verified."""

    __tablename__ = "pa_requirement_sets"
    plan_id: Mapped[str] = mapped_column(String, primary_key=True)
    document_id: Mapped[str | None] = mapped_column(String, nullable=True)
    file_path: Mapped[str] = mapped_column(String)
    file_sha256: Mapped[str] = mapped_column(String(64))
    bundle: Mapped[str | None] = mapped_column(String, nullable=True)
    status: Mapped[str] = mapped_column(String)


class PaRequirementRule(Base):
    __tablename__ = "pa_requirement_rules"
    plan_id: Mapped[str] = mapped_column(
        ForeignKey("pa_requirement_sets.plan_id", ondelete="CASCADE"), primary_key=True
    )
    seq: Mapped[int] = mapped_column(Integer, primary_key=True)
    # "codes:J9271,J9277" | "range:J9000-J9999" | "prefix:Q" | "default"
    matcher: Mapped[str] = mapped_column(String)
    required: Mapped[bool] = mapped_column(Boolean)
    confidence: Mapped[str] = mapped_column(String)
    section: Mapped[str] = mapped_column(Text)
    page: Mapped[int | None] = mapped_column(Integer, nullable=True)
    quote: Mapped[str] = mapped_column(Text)
