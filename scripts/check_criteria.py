"""Check every data/criteria/*.yaml: schema, and that each quote is verbatim in its source.

Run from backend/:  uv run python ../scripts/check_criteria.py
Exit code 1 if any file fails. The same checks gate the registry sync (refused_quote_not_found).
"""

import sys
from functools import cache
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

import yaml  # noqa: E402
from pydantic import ValidationError  # noqa: E402

from app.config import REPO_ROOT, load_settings  # noqa: E402
from app.domain.criteria import CriteriaSet, quote_checks, unverified_quotes  # noqa: E402
from app.ingest.parsers import parse_document  # noqa: E402
from app.registry.catalog import Catalog, load_catalog  # noqa: E402

POLICIES = REPO_ROOT / "data" / "policies"


def _unavailable(catalog: Catalog, document_id: str) -> str | None:
    """Why a cited document can't be checked here, or None if its source file is present."""
    doc = next((d for d in catalog.documents if d.id == document_id), None)
    if doc is None:
        return f"unknown document {document_id} (not in config/payers.yaml)"
    if not (POLICIES / doc.file).is_file():
        return f"source file missing: data/policies/{doc.file}; download it per data/sources.md"
    return None


@cache
def _text(catalog: Catalog, document_id: str) -> str | None:
    """A document's parsed text, or None if it is unavailable (see `_unavailable`).
    (Hashes are not checked here; the registry sync refuses a source that doesn't match.)"""
    if _unavailable(catalog, document_id) is not None:
        return None
    doc = catalog.document(document_id)
    sections = parse_document(
        POLICIES / doc.file,
        doc.format,
        exclude_sections=doc.exclude_sections,
        include_sections=doc.include_sections,
        hyphen_keep_prefixes=load_settings().ingest.hyphen_keep_prefixes,
    )
    return "\n".join(s.text for s in sections)


def check(path: Path, catalog: Catalog) -> list[str]:
    try:
        criteria = CriteriaSet.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    except (yaml.YAMLError, ValidationError) as exc:
        return [f"schema: {exc}"]
    cited = sorted({q.document_id for q in quote_checks(criteria)})
    reasons = {d: r for d in cited if (r := _unavailable(catalog, d)) is not None}
    problems = list(reasons.values())
    problems += [
        f"not verbatim in {q.document_id}: {q.criterion_id} ({q.field})"
        for q in unverified_quotes(criteria, lambda document_id: _text(catalog, document_id))
        if q.document_id not in reasons
    ]
    problems += [
        f"may not cite {d} (must be {criteria.payer}'s own policy or drug list)"
        for d in catalog.uncitable_documents(criteria)
        if d not in reasons
    ]
    if criteria.reviewed_by or criteria.reviewed_on:
        problems.append("note: reviewed_by/reviewed_on are set (only Maitri sets these)")
    return problems


def main() -> None:
    catalog = load_catalog()
    failed = False
    for path in sorted((REPO_ROOT / "data" / "criteria").glob("*.yaml")):
        problems = check(path, catalog)
        status = "OK" if not problems else "PROBLEMS"
        print(f"{status:9} {path.name}")
        for problem in problems:
            print(f"          - {problem}")
        failed = failed or any(not p.startswith("note:") for p in problems)
    raise SystemExit(1 if failed else 0)


if __name__ == "__main__":
    main()
