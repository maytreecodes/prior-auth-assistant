"""Task 35 AC1/AC2: re-ingesting a PDF stores chunks with split words rejoined, and the registry
sync's verbatim check of every criterion still runs over the rejoined text: a quote that now
matches is accepted, one that no longer matches is reported (refused and logged), not hidden.
Synthetic PDF and register in tmp_path, test database only. (The real policy files are
gitignored, so the sync over them is a manual check in the task's "Done when".)"""

import hashlib
from pathlib import Path

import pytest
from sqlalchemy import Engine, text
from structlog.testing import capture_logs

from app.adapters.embeddings.fake import HashEmbedder
from app.ingest.ingest import ingest_documents
from app.registry.catalog import load_catalog
from app.registry.sources import load_sources
from app.registry.sync import SyncReport, sync_registry
from tests.fixtures.pdf import make_pdf

pytestmark = pytest.mark.integration

CATALOG = """
payers:
  - id: uhc
    name: UnitedHealthcare
    plans: [{id: uhc-commercial, plan_type: commercial, name: UHC Commercial, supported: true}]
drugs:
  - id: pembrolizumab
    drug_class: PD-1 inhibitor
    role: target
    products: [{name: Keytruda, hcpcs: J9271}]
documents:
  - {id: doc-pdf, file: policy.pdf, payer: uhc, doc_type: criteria_policy, format: pdf}
coverage:
  - {plan: uhc-commercial, drug: pembrolizumab, document: doc-pdf}
"""

HEADER = "Oncology Medication Clinical Coverage Page {n} of 3"
FOOTER = "Proprietary Information of UnitedHealthcare. Copyright 2026"
PDF = make_pdf(
    [
        [
            HEADER.format(n=1),
            "Coverage Rationale",
            "Covered for metastatic non-",
            "small cell lung cancer when the tumor is PD-",
            "L1 positive and HER2-",
            "positive disease is excluded, for the first-line treat-",
            FOOTER,
        ],
        [
            HEADER.format(n=2),
            "ment of adult patients with a confirmed diagnosis.",
            "Preferred Product Criteria apply.",
            FOOTER,
        ],
        # "treatment" written elsewhere, so the split "treat-" / "ment" drops its hyphen (AC1).
        [HEADER.format(n=3), "References", "Policy history.", "Prior treatment.", FOOTER],
    ]
)
REJOINED_QUOTE = (
    "Covered for metastatic non-small cell lung cancer when the tumor is PD-L1 positive"
)
ACROSS_PAGES_QUOTE = "for the first-line treatment of adult patients with a confirmed diagnosis."
OLD_SPLIT_QUOTE = "for the first-line treat- ment of adult patients"


def _criteria_yaml(quote: str) -> str:
    return f"""
policy_id: doc-pdf
payer: uhc
plan_types: [commercial]
drug: pembrolizumab
hcpcs: [J9271]
policy_version: "v1"
as_of: 2026-11-29
source_url: https://x.test/policy.pdf
reviewed_by: maitri
reviewed_on: 2026-11-30
indications:
  - id: nsclc
    label: NSCLC
    applies_when: {{cancer: nsclc, single_agent: true}}
    criteria:
      - {{id: c1, text: "{quote}", section: Coverage Rationale, page: 1, evidence_needed: [biomarker:PD-L1]}}
"""


@pytest.fixture
def workspace(tmp_path: Path) -> dict[str, Path]:
    for name in ("policies", "criteria", "pa"):
        (tmp_path / name).mkdir()
    (tmp_path / "policies" / "policy.pdf").write_bytes(PDF)
    sha = hashlib.sha256(PDF).hexdigest()
    (tmp_path / "sources.md").write_text(
        "| Document | Local file | Version | URL | Retrieved | SHA-256 |\n|---|---|---|---|---|---|\n"
        f"| Policy | `policy.pdf` | v1 | https://x.test/policy.pdf | 2026-12-01 | `{sha}` |\n",
        encoding="utf-8",
    )
    (tmp_path / "payers.yaml").write_text(CATALOG, encoding="utf-8")
    return {
        "root": tmp_path,
        "policies": tmp_path / "policies",
        "criteria": tmp_path / "criteria",
        "pa": tmp_path / "pa",
    }


def _sync(ws: dict[str, Path], engine: Engine) -> SyncReport:
    return sync_registry(
        engine,
        catalog=load_catalog(ws["root"] / "payers.yaml"),
        sources=load_sources(ws["root"] / "sources.md"),
        policies_dir=ws["policies"],
        criteria_dir=ws["criteria"],
        pa_requirements_dir=ws["pa"],
        demo_allow_unreviewed_criteria=False,
    )


def _write_criteria(ws: dict[str, Path], quote: str) -> None:
    (ws["criteria"] / "doc-pdf--pembrolizumab.yaml").write_text(
        _criteria_yaml(quote), encoding="utf-8"
    )


def test_ac1_ac2_reingest_stores_chunks_with_split_words_rejoined(
    workspace: dict[str, Path], clean_engine: Engine
) -> None:
    assert _sync(workspace, clean_engine).documents == {"doc-pdf": "current"}
    counts = ingest_documents(
        clean_engine,
        HashEmbedder(dim=384),
        load_catalog(workspace["root"] / "payers.yaml"),
        workspace["policies"],
        max_chars=1200,
        overlap=200,
    )
    assert counts.get("doc-pdf", 0) >= 1
    with clean_engine.connect() as conn:
        chunks = " ".join(
            conn.execute(
                text("SELECT text FROM policy_chunks WHERE document_id = 'doc-pdf' ORDER BY seq")
            ).scalars()
        )
    flat = " ".join(chunks.split())
    assert "non-small cell lung cancer" in flat
    assert "PD-L1 positive" in flat
    assert "HER2-positive disease" in flat
    assert "first-line treatment of adult patients" in flat
    for split in ("non- small", "PD- L1", "HER2- positive", "treat- ment"):
        assert split not in flat, split
    assert "Proprietary Information" not in flat


def test_ac2_sync_accepts_a_criterion_quoting_the_rejoined_text(
    workspace: dict[str, Path], clean_engine: Engine
) -> None:
    _write_criteria(workspace, REJOINED_QUOTE)
    assert _sync(workspace, clean_engine).criteria == {"doc-pdf--pembrolizumab": "active"}


def test_ac2_sync_accepts_a_criterion_quoting_a_word_rejoined_across_a_page_break(
    workspace: dict[str, Path], clean_engine: Engine
) -> None:
    _write_criteria(workspace, ACROSS_PAGES_QUOTE)
    assert _sync(workspace, clean_engine).criteria == {"doc-pdf--pembrolizumab": "active"}


def test_ac2_a_reviewed_criterion_that_no_longer_matches_is_reported_not_hidden(
    workspace: dict[str, Path], clean_engine: Engine
) -> None:
    _write_criteria(workspace, OLD_SPLIT_QUOTE)
    with capture_logs() as logs:
        report = _sync(workspace, clean_engine)
    assert report.criteria == {"doc-pdf--pembrolizumab": "refused_quote_not_found"}
    warnings = [e for e in logs if e.get("event") == "criteria_quotes_not_found"]
    assert len(warnings) == 1
    assert warnings[0]["log_level"] == "warning"
    with clean_engine.connect() as conn:
        active = conn.execute(
            text("SELECT active FROM criteria_sets WHERE id = 'doc-pdf--pembrolizumab'")
        ).scalar()
    assert active is False
