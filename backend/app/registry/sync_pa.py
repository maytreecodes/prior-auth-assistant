"""Load `data/pa-requirements/*.yaml` into the registry (design §6.4, §11).

A plan's list becomes `active` only if its plan is in the catalog, its source document is
`current` (hash-verified), it passes the schema, and every quote is verbatim in that document.
Otherwise it is recorded with a `refused_*` status and none of its rules are stored.
"""

import hashlib
from collections.abc import Callable
from pathlib import Path
from typing import Any

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.adapters.pa_requirements import load_pa_list
from app.db.models import PaRequirementRule, PaRequirementSet
from app.domain.criteria import quote_found
from app.domain.pa_requirements import (
    InvalidPaList,
    PaRequirementList,
    codes_missing_from_quotes,
    matcher_label,
)
from app.logging_setup import get_logger
from app.registry.catalog import Catalog

log = get_logger()

DocumentText = Callable[[str], str | None]


def _status(
    pa_list: PaRequirementList, catalog: Catalog, doc_status: dict[str, str], text: DocumentText
) -> str:
    plans = {p.id: p for p in catalog.plans}
    if pa_list.plan not in plans:
        return "refused_unknown_plan"
    if not plans[pa_list.plan].supported:
        return "refused_unsupported_plan"
    if doc_status.get(pa_list.document) != "current":
        return "refused_document_not_current"
    source = text(pa_list.document)
    if source is None or not all(quote_found(q, source) for q in pa_list.all_quotes()):
        return "refused_quote_not_found"
    if codes_missing_from_quotes(pa_list):
        return "refused_codes_not_in_quote"
    return "active"


def _rule_rows(pa_list: PaRequirementList) -> list[dict[str, Any]]:
    rows = [
        {
            "plan_id": pa_list.plan,
            "seq": i,
            "matcher": matcher_label(rule),
            "required": rule.required,
            "confidence": rule.confidence,
            "section": rule.section,
            "page": rule.page,
            "quote": rule.quote,
        }
        for i, rule in enumerate(pa_list.rules)
    ]
    d = pa_list.default
    rows.append(
        {
            "plan_id": pa_list.plan,
            "seq": len(rows),
            "matcher": "default",
            "required": d.required,
            "confidence": d.confidence,
            "section": d.section,
            "page": d.page,
            "quote": d.quote,
        }
    )
    return rows


def sync_pa_lists(
    session: Session,
    catalog: Catalog,
    doc_status: dict[str, str],
    text: DocumentText,
    pa_dir: Path,
) -> dict[str, str]:
    session.execute(delete(PaRequirementRule))
    session.execute(delete(PaRequirementSet))
    statuses: dict[str, str] = {}
    for path in sorted(pa_dir.glob("*.yaml")):
        sha = hashlib.sha256(path.read_bytes()).hexdigest()
        try:
            pa_list = load_pa_list(path)
        except InvalidPaList:
            statuses[path.stem] = "refused_invalid"
            session.add(
                PaRequirementSet(
                    plan_id=path.stem,
                    file_path=path.name,
                    file_sha256=sha,
                    status="refused_invalid",
                )
            )
            log.warning("pa_list_refused", plan_id=path.stem, status="refused_invalid")
            continue
        status = _status(pa_list, catalog, doc_status, text)
        statuses[pa_list.plan] = status
        session.add(
            PaRequirementSet(
                plan_id=pa_list.plan,
                document_id=pa_list.document,
                file_path=path.name,
                file_sha256=sha,
                bundle=pa_list.bundle,
                status=status,
            )
        )
        session.flush()
        if status == "active":
            session.add_all(PaRequirementRule(**row) for row in _rule_rows(pa_list))
        else:
            log.warning("pa_list_refused", plan_id=pa_list.plan, status=status)
    return statuses
