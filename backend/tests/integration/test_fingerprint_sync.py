"""Task 36: the registry sync and the ingest check HTML pages by their text fingerprint, and
PDFs by their whole-file hash. Synthetic policy files in tmp_path, test database only."""

import hashlib
from pathlib import Path

import pytest
from sqlalchemy import Engine, text

from app.adapters.embeddings.fake import HashEmbedder
from app.ingest.ingest import ingest_documents
from app.registry.catalog import load_catalog
from app.registry.fingerprint import document_fingerprint
from app.registry.sources import load_sources
from app.registry.sync import SyncReport, sync_registry
from tests.fixtures.pdf import make_pdf

pytestmark = pytest.mark.integration

CATALOG = """
payers:
  - id: aetna
    name: Aetna
    plans: [{id: aetna-commercial, plan_type: commercial, name: Aetna Commercial, supported: true}]
drugs:
  - id: pembrolizumab
    drug_class: PD-1 inhibitor
    role: target
    products: [{name: Keytruda, hcpcs: J9271}]
documents:
  - {id: doc-html, file: page.html, payer: aetna, doc_type: criteria_policy, format: html}
  - {id: doc-pdf, file: list.pdf, payer: aetna, doc_type: pa_list, format: pdf}
coverage:
  - {plan: aetna-commercial, drug: pembrolizumab, document: doc-html}
"""

VISIBLE_TEXT = "Must be MSI-H for J9271."
PAGE = (
    "<html><head>"
    '<script src="/_Incapsula_Resource?SWJIYLWA=abc123"></script>'
    "</head><body><p>" + VISIBLE_TEXT + "</p></body></html>"
)
PDF = make_pdf([["Precertification list", "J9271 pembrolizumab requires precertification."]])


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _write_sources(root: Path, html_sha: str, pdf_sha: str) -> None:
    rows = [
        f"| Page | `page.html` | v1 | https://x.test/page | 2026-12-01 | `{html_sha}` |",
        f"| List | `list.pdf` | v1 | https://x.test/list | 2026-12-01 | `{pdf_sha}` |",
    ]
    (root / "sources.md").write_text(
        "| Document | Local file | Version | URL | Retrieved | SHA-256 |\n|---|---|---|---|---|---|\n"
        + "\n".join(rows)
        + "\n",
        encoding="utf-8",
    )


@pytest.fixture
def workspace(tmp_path: Path) -> dict[str, Path]:
    """page.html registered by its text fingerprint, list.pdf by its whole-file hash."""
    policies = tmp_path / "policies"
    for name in ("policies", "criteria", "pa"):
        (tmp_path / name).mkdir()
    (policies / "page.html").write_text(PAGE, encoding="utf-8")
    (policies / "list.pdf").write_bytes(PDF)
    _write_sources(tmp_path, _sha(VISIBLE_TEXT.encode()), _sha(PDF))
    (tmp_path / "payers.yaml").write_text(CATALOG, encoding="utf-8")
    return {
        "root": tmp_path,
        "policies": policies,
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


def _ingest(ws: dict[str, Path], engine: Engine) -> dict[str, int]:
    return ingest_documents(
        engine,
        HashEmbedder(dim=384),
        load_catalog(ws["root"] / "payers.yaml"),
        ws["policies"],
        max_chars=500,
        overlap=50,
    )


def _status(engine: Engine, doc_id: str) -> str:
    with engine.connect() as conn:
        return str(
            conn.execute(
                text("SELECT status FROM policy_documents WHERE id = :id"), {"id": doc_id}
            ).scalar()
        )


# --- AC1 / AC2: the sync checks HTML by text fingerprint, PDFs by whole-file hash -----------


def test_ac2_sync_marks_an_html_page_registered_by_its_text_fingerprint_current(
    workspace: dict[str, Path], clean_engine: Engine
) -> None:
    report = _sync(workspace, clean_engine)
    assert report.documents == {"doc-html": "current", "doc-pdf": "current"}
    assert _status(clean_engine, "doc-html") == "current"


def test_ac2_sync_no_longer_accepts_the_whole_file_hash_for_html(
    workspace: dict[str, Path], clean_engine: Engine
) -> None:
    _write_sources(workspace["root"], _sha(PAGE.encode()), _sha(PDF))
    assert _sync(workspace, clean_engine).documents["doc-html"] == "hash_mismatch"


def test_ac2_sync_and_fingerprint_function_agree(
    workspace: dict[str, Path], clean_engine: Engine
) -> None:
    page = workspace["policies"] / "page.html"
    pdf = workspace["policies"] / "list.pdf"
    _write_sources(
        workspace["root"], document_fingerprint(page, "html"), document_fingerprint(pdf, "pdf")
    )
    assert _sync(workspace, clean_engine).documents == {
        "doc-html": "current",
        "doc-pdf": "current",
    }


# --- AC3: scripts don't matter, text does (sync) --------------------------------------------


def test_ac3_a_fresh_copy_with_a_different_script_is_still_current(
    workspace: dict[str, Path], clean_engine: Engine
) -> None:
    (workspace["policies"] / "page.html").write_text(
        PAGE.replace("SWJIYLWA=abc123", "XKQPZRTV=zz9876").replace(
            "<body>", "<body><script>var t='r4nd0m';</script>"
        ),
        encoding="utf-8",
    )
    assert _sync(workspace, clean_engine).documents["doc-html"] == "current"


def test_ac3_a_one_word_change_in_the_visible_text_is_hash_mismatch(
    workspace: dict[str, Path], clean_engine: Engine
) -> None:
    (workspace["policies"] / "page.html").write_text(
        PAGE.replace("MSI-H", "MSI-L"), encoding="utf-8"
    )
    assert _sync(workspace, clean_engine).documents["doc-html"] == "hash_mismatch"
    assert _status(clean_engine, "doc-html") == "hash_mismatch"


# --- AC2: the ingest's "changed since sync" check uses the same fingerprint -----------------


def test_ac2_ingest_accepts_a_page_whose_script_changed_since_sync(
    workspace: dict[str, Path], clean_engine: Engine
) -> None:
    _sync(workspace, clean_engine)
    (workspace["policies"] / "page.html").write_text(
        PAGE.replace("SWJIYLWA=abc123", "XKQPZRTV=zz9876"), encoding="utf-8"
    )
    counts = _ingest(workspace, clean_engine)
    assert counts.get("doc-html") == 1
    assert _status(clean_engine, "doc-html") == "current"
    with clean_engine.connect() as conn:
        chunk_text = conn.execute(
            text("SELECT text FROM policy_chunks WHERE document_id = 'doc-html'")
        ).scalar()
    assert chunk_text is not None and VISIBLE_TEXT in chunk_text


def test_ac2_ingest_refuses_a_page_whose_text_changed_since_sync(
    workspace: dict[str, Path], clean_engine: Engine
) -> None:
    _sync(workspace, clean_engine)
    (workspace["policies"] / "page.html").write_text(
        PAGE.replace("MSI-H", "MSI-L"), encoding="utf-8"
    )
    counts = _ingest(workspace, clean_engine)
    assert "doc-html" not in counts
    assert _status(clean_engine, "doc-html") == "hash_mismatch"
    with clean_engine.connect() as conn:
        n = conn.execute(
            text("SELECT count(*) FROM policy_chunks WHERE document_id = 'doc-html'")
        ).scalar()
    assert n == 0


def test_edge_ingest_refuses_a_pdf_changed_by_one_byte_since_sync(
    workspace: dict[str, Path], clean_engine: Engine
) -> None:
    _sync(workspace, clean_engine)
    (workspace["policies"] / "list.pdf").write_bytes(PDF + b"\n")
    counts = _ingest(workspace, clean_engine)
    assert "doc-pdf" not in counts
    assert _status(clean_engine, "doc-pdf") == "hash_mismatch"


# --- Edge cases (sync) ----------------------------------------------------------------------


def test_edge_a_missing_html_file_is_still_missing(
    workspace: dict[str, Path], clean_engine: Engine
) -> None:
    (workspace["policies"] / "page.html").unlink()
    assert _sync(workspace, clean_engine).documents["doc-html"] == "missing"


def test_edge_a_pdf_changed_by_one_byte_is_hash_mismatch(
    workspace: dict[str, Path], clean_engine: Engine
) -> None:
    (workspace["policies"] / "list.pdf").write_bytes(PDF + b"\n")
    assert _sync(workspace, clean_engine).documents["doc-pdf"] == "hash_mismatch"


def test_edge_an_empty_html_file_syncs_without_error(
    workspace: dict[str, Path], clean_engine: Engine
) -> None:
    (workspace["policies"] / "page.html").write_bytes(b"")
    _write_sources(workspace["root"], _sha(b""), _sha(PDF))
    assert _sync(workspace, clean_engine).documents["doc-html"] == "current"


def test_edge_whitespace_only_reformatting_stays_current(
    workspace: dict[str, Path], clean_engine: Engine
) -> None:
    (workspace["policies"] / "page.html").write_text(
        "<html>\n  <head>\n  </head>\n  <body>\n    <p>\n      Must be\n      MSI-H for"
        "   J9271.\n    </p>\n  </body>\n</html>\n",
        encoding="utf-8",
    )
    assert _sync(workspace, clean_engine).documents["doc-html"] == "current"


def test_edge_non_utf8_html_syncs_without_crashing(
    workspace: dict[str, Path], clean_engine: Engine
) -> None:
    page = workspace["policies"] / "page.html"
    page.write_bytes(b"<html><body><p>Caf\xe9 policy</p></body></html>")
    _write_sources(workspace["root"], document_fingerprint(page, "html"), _sha(PDF))
    assert _sync(workspace, clean_engine).documents["doc-html"] == "current"
    (workspace["policies"] / "page.html").write_bytes(
        b"<html><body><p>Caf\xe9 policies</p></body></html>"
    )
    assert _sync(workspace, clean_engine).documents["doc-html"] == "hash_mismatch"
