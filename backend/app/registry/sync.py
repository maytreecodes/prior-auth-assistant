"""Load the reviewed files in git into the registry tables (design §11, "coverage registry").

The files stay the source of truth in the prototype. This refuses:
- a document whose fingerprint (`registry/fingerprint.py`: page text for HTML, whole file
  otherwise) doesn't match `data/sources.md` (status `hash_mismatch`)
- a document with no register row (`not_registered`) or no local file (`missing`)
- a criteria file that fails the schema, or whose quotes (including FDA-label quotes and
  `human_review_if`) are not verbatim in the hash-verified document they cite, or that cites
  (`document:`) anything but its own payer's policy or drug list — even with the demo switch on
- a criteria file without `reviewed_by` + `reviewed_on` — unless Maitri's demo switch is on,
  in which case it is loaded and flagged `unreviewed` (design D14)
Running it twice gives the same rows.
"""

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError
from sqlalchemy import Engine, delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.config import HYPHEN_KEEP_PREFIXES
from app.db.models import (
    CriteriaSet,
    Drug,
    DrugCode,
    Payer,
    Plan,
    PolicyChunk,
    PolicyCoverage,
    PolicyDocument,
)
from app.domain.criteria import CriteriaSet as CriteriaDocument
from app.domain.criteria import criteria_set_id, review_state, unverified_quotes
from app.ingest.parsers import parse_document
from app.logging_setup import get_logger
from app.registry.catalog import Catalog
from app.registry.fingerprint import document_fingerprint
from app.registry.sources import SourceEntry
from app.registry.sync_pa import sync_pa_lists

log = get_logger()


@dataclass
class SyncReport:
    documents: dict[str, str] = field(default_factory=dict)
    criteria: dict[str, str] = field(default_factory=dict)
    pa_lists: dict[str, str] = field(default_factory=dict)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _upsert(session: Session, model: Any, rows: list[dict[str, Any]], keys: list[str]) -> None:
    if not rows:
        return
    stmt = insert(model).values(rows)
    updates = {c: stmt.excluded[c] for c in rows[0] if c not in keys}
    session.execute(stmt.on_conflict_do_update(index_elements=keys, set_=updates))


def _document_status(path: Path, fmt: str, source: SourceEntry | None) -> str:
    if source is None:
        return "not_registered"
    if not path.is_file():
        return "missing"
    return "current" if document_fingerprint(path, fmt) == source.sha256 else "hash_mismatch"


def _sync_catalog(session: Session, catalog: Catalog) -> None:
    _upsert(
        session,
        Payer,
        [{"id": p.id, "name": p.name, "active": True} for p in catalog.payers],
        ["id"],
    )
    _upsert(
        session,
        Plan,
        [
            {
                "id": p.id,
                "payer_id": p.payer_id,
                "plan_type": p.plan_type,
                "name": p.name,
                "supported": p.supported,
            }
            for p in catalog.plans
        ],
        ["id"],
    )
    _upsert(
        session,
        Drug,
        [
            {"id": d.id, "drug_class": d.drug_class, "role": d.role, "supported": True}
            for d in catalog.drugs
        ],
        ["id"],
    )
    _upsert(
        session,
        DrugCode,
        [
            {
                "hcpcs": p.hcpcs,
                "drug_id": d.id,
                "product_name": p.name,
                "biosimilar": p.biosimilar,
                "branded": p.branded,
            }
            for d in catalog.drugs
            for p in d.products
        ],
        ["hcpcs"],
    )


def _sync_documents(
    session: Session, catalog: Catalog, sources: dict[str, SourceEntry], policies_dir: Path
) -> dict[str, str]:
    statuses: dict[str, str] = {}
    rows = []
    for doc in catalog.documents:
        source = sources.get(doc.file)
        status = _document_status(policies_dir / doc.file, doc.format, source)
        statuses[doc.id] = status
        if status != "current":
            log.warning("policy_document_refused", document_id=doc.id, status=status)
        rows.append(
            {
                "id": doc.id,
                "payer_id": doc.payer,
                "doc_type": doc.doc_type,
                "title": source.title if source else doc.id,
                "version": source.version if source else None,
                "url": source.url if source else None,
                "retrieved": source.retrieved if source else None,
                "sha256": source.sha256 if source else None,
                "local_file": doc.file,
                "format": doc.format,
                "status": status,
            }
        )
    _upsert(session, PolicyDocument, rows, ["id"])
    session.execute(delete(PolicyCoverage))
    _upsert(
        session,
        PolicyCoverage,
        [
            {"plan_id": c.plan, "drug_id": c.drug, "document_id": c.document}
            for c in catalog.coverage
        ],
        ["plan_id", "drug_id"],
    )
    return statuses


class _DocumentTexts:
    """Parsed full text of current documents, for verbatim-quote checks (parsed once each)."""

    def __init__(
        self,
        catalog: Catalog,
        doc_status: dict[str, str],
        policies_dir: Path,
        hyphen_keep_prefixes: Sequence[str],
    ) -> None:
        self._keep = hyphen_keep_prefixes
        self._catalog = catalog
        self._status = doc_status
        self._dir = policies_dir
        self._cache: dict[str, str] = {}

    def text(self, document_id: str) -> str | None:
        if self._status.get(document_id) != "current":
            return None
        if document_id not in self._cache:
            doc = self._catalog.document(document_id)
            sections = parse_document(
                self._dir / doc.file,
                doc.format,
                exclude_sections=doc.exclude_sections,
                include_sections=doc.include_sections,
                hyphen_keep_prefixes=self._keep,
            )
            self._cache[document_id] = "\n".join(sec.text for sec in sections)
        return self._cache[document_id]


def _criteria_status(
    data: dict[str, Any],
    doc_status: dict[str, str],
    texts: _DocumentTexts,
    catalog: Catalog,
    demo: bool,
) -> str:
    """Order matters: a criterion that isn't verbatim, or that cites a document it may not
    (another payer's, or an FDA label as policy), is refused even with the demo switch."""
    policy_id = data.get("policy_id")
    if policy_id not in doc_status:
        return "refused_unknown_document"
    if doc_status[policy_id] != "current":
        return "refused_document_not_current"  # tampered, missing or unregistered source
    try:
        criteria = CriteriaDocument.model_validate(data)
    except ValidationError:
        return "refused_invalid"
    failed = unverified_quotes(criteria, texts.text)
    if failed:
        log.warning(
            "criteria_quotes_not_found",
            criteria_set=criteria_set_id(criteria.policy_id, criteria.drug),
            quotes=sorted({f"{q.criterion_id} ({q.field}) in {q.document_id}" for q in failed}),
        )
        return "refused_quote_not_found"
    uncitable = catalog.uncitable_documents(criteria)
    if uncitable:
        log.warning(
            "criteria_uncitable_documents",
            criteria_set=criteria_set_id(criteria.policy_id, criteria.drug),
            documents=uncitable,
        )
        return "refused_invalid_citation"
    state = review_state(criteria.reviewed_by, criteria.reviewed_on)
    if state == "reviewed":
        return "active"
    if state == "incomplete":
        return "refused_incomplete_review"
    return "active_unreviewed_demo" if demo else "refused_unreviewed"


def _read_criteria(path: Path) -> dict[str, Any] | None:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError:
        return None
    return data if isinstance(data, dict) else None


def _sync_criteria(
    session: Session,
    doc_status: dict[str, str],
    texts: _DocumentTexts,
    catalog: Catalog,
    criteria_dir: Path,
    demo: bool,
) -> dict[str, str]:
    statuses: dict[str, str] = {}
    rows: dict[str, dict[str, Any]] = {}
    for path in sorted(criteria_dir.glob("*.yaml")):
        data = _read_criteria(path)
        if data is None:
            statuses[path.stem] = "refused_malformed"
            log.warning("criteria_refused", file=path.name, status="refused_malformed")
            continue
        policy_id = str(data.get("policy_id") or path.stem)
        set_id = criteria_set_id(policy_id, data.get("drug"))
        if set_id in rows:
            statuses[f"{set_id} ({path.name})"] = "refused_duplicate"
            log.warning("criteria_refused", file=path.name, status="refused_duplicate")
            continue
        status = _criteria_status(data, doc_status, texts, catalog, demo)
        statuses[set_id] = status
        if status.startswith("refused"):
            log.warning("criteria_refused", criteria_set=set_id, status=status)
        rows[set_id] = {
            "id": set_id,
            "document_id": policy_id if policy_id in doc_status else None,
            "file_path": path.name,
            "file_sha256": _sha256(path),
            "reviewed_by": str(data["reviewed_by"]) if data.get("reviewed_by") else None,
            "reviewed_on": str(data["reviewed_on"]) if data.get("reviewed_on") else None,
            "policy_version": str(data["policy_version"]) if data.get("policy_version") else None,
            "status": status,
            "active": status.startswith("active"),
            "unreviewed": status == "active_unreviewed_demo",
        }
    session.execute(delete(CriteriaSet))
    _upsert(session, CriteriaSet, list(rows.values()), ["id"])
    return statuses


def _retire_removed(session: Session, catalog: Catalog) -> None:
    """Entries no longer in payers.yaml stay for the audit trail but are switched off."""
    payer_ids = [p.id for p in catalog.payers]
    plan_ids = [p.id for p in catalog.plans]
    drug_ids = [d.id for d in catalog.drugs]
    doc_ids = [d.id for d in catalog.documents]
    session.execute(update(Payer).where(Payer.id.not_in(payer_ids)).values(active=False))
    session.execute(update(Plan).where(Plan.id.not_in(plan_ids)).values(supported=False))
    session.execute(update(Drug).where(Drug.id.not_in(drug_ids)).values(supported=False))
    session.execute(
        update(PolicyDocument).where(PolicyDocument.id.not_in(doc_ids)).values(status="superseded")
    )


def _drop_chunks_of_non_current_documents(session: Session) -> None:
    current = select(PolicyDocument.id).where(PolicyDocument.status == "current")
    session.execute(delete(PolicyChunk).where(PolicyChunk.document_id.not_in(current)))


def sync_registry(
    engine: Engine,
    *,
    catalog: Catalog,
    sources: dict[str, SourceEntry],
    policies_dir: Path,
    criteria_dir: Path,
    pa_requirements_dir: Path,
    demo_allow_unreviewed_criteria: bool,
    hyphen_keep_prefixes: Sequence[str] = HYPHEN_KEEP_PREFIXES,
) -> SyncReport:
    report = SyncReport()
    with Session(engine) as session, session.begin():
        _sync_catalog(session, catalog)
        report.documents = _sync_documents(session, catalog, sources, policies_dir)
        _retire_removed(session, catalog)
        _drop_chunks_of_non_current_documents(session)
        texts = _DocumentTexts(catalog, report.documents, policies_dir, hyphen_keep_prefixes)
        report.criteria = _sync_criteria(
            session, report.documents, texts, catalog, criteria_dir, demo_allow_unreviewed_criteria
        )
        report.pa_lists = sync_pa_lists(
            session, catalog, report.documents, texts.text, pa_requirements_dir
        )
    log.info(
        "registry_synced",
        documents=report.documents,
        criteria=report.criteria,
        pa_lists=report.pa_lists,
    )
    return report
