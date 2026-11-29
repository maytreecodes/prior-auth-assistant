"""Check every data/criteria/*.yaml: schema, and that each quote is verbatim in its source.

Run from backend/:  uv run python ../scripts/check_criteria.py
Exit code 1 if any file fails. The same checks gate the registry sync (refused_quote_not_found).
"""

import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

import yaml  # noqa: E402
from pydantic import ValidationError  # noqa: E402

from app.config import REPO_ROOT  # noqa: E402
from app.domain.criteria import CriteriaSet, quote_found, unverified_quotes  # noqa: E402
from app.ingest.parsers import parse_document  # noqa: E402
from app.registry.catalog import Catalog, load_catalog  # noqa: E402


def _text(catalog: Catalog, document_id: str) -> str:
    doc = catalog.document(document_id)
    sections = parse_document(
        REPO_ROOT / "data" / "policies" / doc.file,
        doc.format,
        exclude_sections=doc.exclude_sections,
        include_sections=doc.include_sections,
    )
    return "\n".join(s.text for s in sections)


def check(path: Path, catalog: Catalog) -> list[str]:
    try:
        criteria = CriteriaSet.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    except (yaml.YAMLError, ValidationError) as exc:
        return [f"schema: {exc}"]
    problems = [
        f"not verbatim: {cid}"
        for cid in unverified_quotes(criteria, _text(catalog, criteria.policy_id))
    ]
    for c in criteria.all_criteria():
        ref = c.fda_label_ref
        if ref is not None and not quote_found(ref.text, _text(catalog, ref.document)):
            problems.append(f"FDA label quote not verbatim: {c.id}")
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
