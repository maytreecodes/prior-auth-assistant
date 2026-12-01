from pathlib import Path

import pytest
from sqlalchemy import Engine, text

from app.adapters.embeddings.fake import HashEmbedder
from app.ingest.ingest import ingest_documents
from app.registry.catalog import load_catalog
from app.registry.fingerprint import document_fingerprint
from app.registry.sources import load_sources
from app.registry.sync import sync_registry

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
  - {id: doc-ok, file: ok.html, payer: aetna, doc_type: criteria_policy, format: html}
  - {id: doc-tampered, file: tampered.html, payer: aetna, doc_type: criteria_policy, format: html}
  - {id: doc-missing, file: missing.html, payer: aetna, doc_type: criteria_policy, format: html}
  - {id: doc-unregistered, file: unregistered.html, payer: aetna, doc_type: pa_list, format: html}
coverage:
  - {plan: aetna-commercial, drug: pembrolizumab, document: doc-ok}
"""

OK_HTML = "<html><body><main><h2>Policy</h2><p>Must be MSI-H for J9271.</p></main></body></html>"


def _html_fingerprint(path: Path) -> str:
    return document_fingerprint(path, "html")


@pytest.fixture
def workspace(tmp_path: Path) -> dict[str, Path]:
    policies = tmp_path / "policies"
    criteria = tmp_path / "criteria"
    policies.mkdir()
    criteria.mkdir()
    (policies / "ok.html").write_text(OK_HTML, encoding="utf-8")
    (policies / "tampered.html").write_text(OK_HTML + "<p>edited</p>", encoding="utf-8")
    (policies / "unregistered.html").write_text(OK_HTML, encoding="utf-8")
    ok_sha = _html_fingerprint(policies / "ok.html")
    rows = [
        f"| OK policy | `ok.html` | v1 | https://x.test/ok | 2026-11-29 | `{ok_sha}` |",
        f"| Tampered | `tampered.html` | v1 | https://x.test/t | 2026-11-29 | `{ok_sha}` |",
        f"| Missing | `missing.html` | v1 | https://x.test/m | 2026-11-29 | `{'d' * 64}` |",
    ]
    (tmp_path / "sources.md").write_text(
        "| Document | Local file | Version | URL | Retrieved | SHA-256 |\n|---|---|---|---|---|---|\n"
        + "\n".join(rows)
        + "\n",
        encoding="utf-8",
    )
    (tmp_path / "payers.yaml").write_text(CATALOG, encoding="utf-8")
    (tmp_path / "pa").mkdir()
    return {"root": tmp_path, "policies": policies, "criteria": criteria, "pa": tmp_path / "pa"}


def _sync(ws: dict[str, Path], engine: Engine, demo: bool = False):  # type: ignore[no-untyped-def]
    return sync_registry(
        engine,
        catalog=load_catalog(ws["root"] / "payers.yaml"),
        sources=load_sources(ws["root"] / "sources.md"),
        policies_dir=ws["policies"],
        criteria_dir=ws["criteria"],
        pa_requirements_dir=ws["pa"],
        demo_allow_unreviewed_criteria=demo,
    )


def test_document_statuses(workspace: dict[str, Path], clean_engine: Engine) -> None:
    report = _sync(workspace, clean_engine)
    assert report.documents == {
        "doc-ok": "current",
        "doc-tampered": "hash_mismatch",
        "doc-missing": "missing",
        "doc-unregistered": "not_registered",
    }
    with clean_engine.connect() as conn:
        row = conn.execute(
            text("SELECT url, version, sha256, status FROM policy_documents WHERE id='doc-ok'")
        ).one()
    assert row.url == "https://x.test/ok"
    assert row.status == "current"


def test_registry_rows_and_idempotent_resync(
    workspace: dict[str, Path], clean_engine: Engine
) -> None:
    _sync(workspace, clean_engine)
    _sync(workspace, clean_engine)
    with clean_engine.connect() as conn:
        counts = {
            t: conn.execute(text(f"SELECT count(*) FROM {t}")).scalar()  # noqa: S608
            for t in (
                "payers",
                "plans",
                "drugs",
                "drug_codes",
                "policy_documents",
                "policy_coverage",
            )
        }
    assert counts == {
        "payers": 1,
        "plans": 1,
        "drugs": 1,
        "drug_codes": 1,
        "policy_documents": 4,
        "policy_coverage": 1,
    }


def _criteria_yaml(
    policy_id: str = "doc-ok",
    reviewed_by: str = "maitri",
    reviewed_on: str = "2026-11-30",
    quote: str = "Must be MSI-H for J9271.",
) -> str:
    """A schema-valid criteria file whose one quote is (by default) verbatim in ok.html."""
    return f"""
policy_id: {policy_id}
payer: aetna
plan_types: [commercial]
drug: pembrolizumab
hcpcs: [J9271]
policy_version: v1
as_of: 2026-11-29
source_url: https://x.test/ok
reviewed_by: {reviewed_by}
reviewed_on: {reviewed_on}
indications:
  - id: crc
    label: CRC
    applies_when: {{cancer: crc, single_agent: true}}
    criteria:
      - {{id: c1, text: "{quote}", section: Policy, evidence_needed: [biomarker:MSI]}}
"""


def _criteria(ws: dict[str, Path], reviewed_by: str, reviewed_on: str) -> None:
    (ws["criteria"] / "doc-ok.yaml").write_text(
        _criteria_yaml(reviewed_by=reviewed_by, reviewed_on=reviewed_on), encoding="utf-8"
    )


def test_unreviewed_criteria_are_refused(workspace: dict[str, Path], clean_engine: Engine) -> None:
    _criteria(workspace, "null", "null")
    assert _sync(workspace, clean_engine).criteria == {
        "doc-ok--pembrolizumab": "refused_unreviewed"
    }
    with clean_engine.connect() as conn:
        active = conn.execute(
            text("SELECT active FROM criteria_sets WHERE id='doc-ok--pembrolizumab'")
        ).scalar()
    assert active is False


def test_demo_switch_loads_unreviewed_criteria_flagged(
    workspace: dict[str, Path], clean_engine: Engine
) -> None:
    _criteria(workspace, "null", "null")
    report = _sync(workspace, clean_engine, demo=True)
    assert report.criteria == {"doc-ok--pembrolizumab": "active_unreviewed_demo"}
    with clean_engine.connect() as conn:
        row = conn.execute(
            text("SELECT active, unreviewed FROM criteria_sets WHERE id='doc-ok--pembrolizumab'")
        ).one()
    assert (row.active, row.unreviewed) == (True, True)


def test_review_without_date_is_refused(workspace: dict[str, Path], clean_engine: Engine) -> None:
    _criteria(workspace, "maitri", "null")
    assert _sync(workspace, clean_engine).criteria == {
        "doc-ok--pembrolizumab": "refused_incomplete_review"
    }


def test_reviewed_criteria_are_active(workspace: dict[str, Path], clean_engine: Engine) -> None:
    _criteria(workspace, "maitri", "2026-11-30")
    assert _sync(workspace, clean_engine).criteria == {"doc-ok--pembrolizumab": "active"}


def test_criteria_for_unknown_document_are_refused(
    workspace: dict[str, Path], clean_engine: Engine
) -> None:
    (workspace["criteria"] / "x.yaml").write_text(
        _criteria_yaml(policy_id="ghost"), encoding="utf-8"
    )
    assert _sync(workspace, clean_engine).criteria == {
        "ghost--pembrolizumab": "refused_unknown_document"
    }


def test_ingest_only_current_documents_and_reingest_replaces(
    workspace: dict[str, Path], clean_engine: Engine
) -> None:
    catalog = load_catalog(workspace["root"] / "payers.yaml")
    _sync(workspace, clean_engine)
    embedder = HashEmbedder(dim=384)
    first = ingest_documents(
        clean_engine, embedder, catalog, workspace["policies"], max_chars=500, overlap=50
    )
    second = ingest_documents(
        clean_engine, embedder, catalog, workspace["policies"], max_chars=500, overlap=50
    )
    assert first == second == {"doc-ok": 1}
    with clean_engine.connect() as conn:
        rows = conn.execute(text("SELECT id, document_id, text FROM policy_chunks")).all()
    assert len(rows) == 1
    assert rows[0].document_id == "doc-ok"
    assert "Must be MSI-H for J9271." in rows[0].text


def _ingest(ws: dict[str, Path], engine: Engine) -> dict[str, int]:
    return ingest_documents(
        engine,
        HashEmbedder(dim=384),
        load_catalog(ws["root"] / "payers.yaml"),
        ws["policies"],
        max_chars=500,
        overlap=50,
    )


def _chunk_docs(engine: Engine) -> list[str]:
    with engine.connect() as conn:
        return list(conn.execute(text("SELECT DISTINCT document_id FROM policy_chunks")).scalars())


def test_tampered_after_ingest_removes_its_chunks_on_resync_and_ingest(
    workspace: dict[str, Path], clean_engine: Engine
) -> None:
    _sync(workspace, clean_engine)
    _ingest(workspace, clean_engine)
    assert _chunk_docs(clean_engine) == ["doc-ok"]
    (workspace["policies"] / "ok.html").write_text(OK_HTML + "<p>edited</p>", encoding="utf-8")
    assert _sync(workspace, clean_engine).documents["doc-ok"] == "hash_mismatch"
    assert _ingest(workspace, clean_engine) == {}
    assert _chunk_docs(clean_engine) == []


def test_ingest_rehashes_and_refuses_a_file_changed_since_sync(
    workspace: dict[str, Path], clean_engine: Engine
) -> None:
    _sync(workspace, clean_engine)
    _ingest(workspace, clean_engine)
    (workspace["policies"] / "ok.html").write_text(OK_HTML + "<p>edited</p>", encoding="utf-8")
    assert _ingest(workspace, clean_engine) == {}
    assert _chunk_docs(clean_engine) == []
    with clean_engine.connect() as conn:
        status = conn.execute(
            text("SELECT status FROM policy_documents WHERE id='doc-ok'")
        ).scalar()
    assert status == "hash_mismatch"


def test_empty_document_logs_a_warning_and_has_no_chunks(
    workspace: dict[str, Path], clean_engine: Engine
) -> None:
    from structlog.testing import capture_logs

    empty = b"<html><body></body></html>"
    (workspace["policies"] / "ok.html").write_bytes(empty)
    sources = (workspace["root"] / "sources.md").read_text(encoding="utf-8")
    old_sha = sources.split("`ok.html` | v1 | https://x.test/ok | 2026-11-29 | `")[1][:64]
    new_sha = _html_fingerprint(workspace["policies"] / "ok.html")
    (workspace["root"] / "sources.md").write_text(
        sources.replace(old_sha, new_sha), encoding="utf-8"
    )
    _sync(workspace, clean_engine)
    with capture_logs() as logs:
        assert _ingest(workspace, clean_engine) == {}
    assert any(e["event"] == "policy_document_empty" and e["document_id"] == "doc-ok" for e in logs)


def test_criteria_for_a_non_current_document_are_refused(
    workspace: dict[str, Path], clean_engine: Engine
) -> None:
    (workspace["criteria"] / "t.yaml").write_text(
        _criteria_yaml(policy_id="doc-tampered"), encoding="utf-8"
    )
    assert _sync(workspace, clean_engine).criteria == {
        "doc-tampered--pembrolizumab": "refused_document_not_current"
    }


@pytest.mark.parametrize("body", ["policy_id: [unclosed\n", "- just\n- a list\n"])
def test_malformed_criteria_file_is_refused_not_fatal(
    workspace: dict[str, Path], clean_engine: Engine, body: str
) -> None:
    (workspace["criteria"] / "bad.yaml").write_text(body, encoding="utf-8")
    report = _sync(workspace, clean_engine)
    assert report.criteria == {"bad": "refused_malformed"}
    assert report.documents["doc-ok"] == "current"  # the rest of the sync still ran


def test_duplicate_criteria_policy_id_is_refused(
    workspace: dict[str, Path], clean_engine: Engine
) -> None:
    for name in ("a.yaml", "b.yaml"):
        (workspace["criteria"] / name).write_text(_criteria_yaml(), encoding="utf-8")
    report = _sync(workspace, clean_engine)
    assert report.criteria == {
        "doc-ok--pembrolizumab": "active",
        "doc-ok--pembrolizumab (b.yaml)": "refused_duplicate",
    }


def _dump(engine: Engine) -> dict[str, list[tuple[object, ...]]]:
    tables = {
        "payers": "id",
        "plans": "id",
        "drugs": "id",
        "drug_codes": "hcpcs",
        "policy_coverage": "plan_id, drug_id",
        "criteria_sets": "id",
    }
    with engine.connect() as conn:
        out = {
            t: [tuple(r) for r in conn.execute(text(f"SELECT * FROM {t} ORDER BY {k}"))]  # noqa: S608
            for t, k in tables.items()
        }
        out["policy_documents"] = [
            tuple(r)
            for r in conn.execute(
                text(
                    "SELECT id, payer_id, doc_type, title, version, url, retrieved, sha256,"
                    " local_file, format, status FROM policy_documents ORDER BY id"
                )
            )
        ]
    return out


def test_resync_leaves_identical_rows(workspace: dict[str, Path], clean_engine: Engine) -> None:
    _criteria(workspace, "maitri", "2026-11-30")
    _sync(workspace, clean_engine)
    first = _dump(clean_engine)
    _sync(workspace, clean_engine)
    assert _dump(clean_engine) == first


def test_entries_removed_from_the_catalog_are_retired(
    workspace: dict[str, Path], clean_engine: Engine
) -> None:
    _sync(workspace, clean_engine)
    _ingest(workspace, clean_engine)
    catalog = (workspace["root"] / "payers.yaml").read_text(encoding="utf-8")
    trimmed = catalog.replace(
        "  - {id: doc-ok, file: ok.html, payer: aetna, doc_type: criteria_policy, format: html}\n",
        "",
    ).replace("  - {plan: aetna-commercial, drug: pembrolizumab, document: doc-ok}\n", "")
    (workspace["root"] / "payers.yaml").write_text(trimmed, encoding="utf-8")
    _sync(workspace, clean_engine)
    with clean_engine.connect() as conn:
        status = conn.execute(
            text("SELECT status FROM policy_documents WHERE id='doc-ok'")
        ).scalar()
    assert status == "superseded"
    assert _ingest(workspace, clean_engine) == {}
    assert _chunk_docs(clean_engine) == []


def test_embedding_size_must_match_the_table(clean_engine: Engine) -> None:
    from app.ingest.chunking import Chunk
    from app.ingest.ingest import store_chunks

    with pytest.raises(ValueError, match="384"):
        store_chunks(clean_engine, HashEmbedder(dim=8), [Chunk("d#a#p0#0", "d", "a", None, 0, "x")])


def test_criteria_quote_not_in_the_policy_is_refused(
    workspace: dict[str, Path], clean_engine: Engine
) -> None:
    (workspace["criteria"] / "doc-ok.yaml").write_text(
        _criteria_yaml(quote="Must be MSI-H or TMB-high for J9271."), encoding="utf-8"
    )
    assert _sync(workspace, clean_engine).criteria == {
        "doc-ok--pembrolizumab": "refused_quote_not_found"
    }


def test_criteria_that_fail_the_schema_are_refused(
    workspace: dict[str, Path], clean_engine: Engine
) -> None:
    (workspace["criteria"] / "doc-ok.yaml").write_text(
        "policy_id: doc-ok\nreviewed_by: maitri\nreviewed_on: 2026-11-30\n", encoding="utf-8"
    )
    assert _sync(workspace, clean_engine).criteria == {"doc-ok": "refused_invalid"}


def test_unreviewed_and_unverified_reports_the_quote_problem_first(
    workspace: dict[str, Path], clean_engine: Engine
) -> None:
    # Even the demo switch can't let a non-verbatim criterion through.
    (workspace["criteria"] / "doc-ok.yaml").write_text(
        _criteria_yaml(reviewed_by="null", reviewed_on="null", quote="Invented criterion text."),
        encoding="utf-8",
    )
    assert _sync(workspace, clean_engine, demo=True).criteria == {
        "doc-ok--pembrolizumab": "refused_quote_not_found"
    }


def test_fda_label_quote_must_be_verbatim_too(
    workspace: dict[str, Path], clean_engine: Engine
) -> None:
    label = "<html><body><main><h2>1.9 MSI-H CRC</h2><p>KEYTRUDA is indicated for MSI-H colorectal cancer.</p></main></body></html>"
    (workspace["policies"] / "label.html").write_text(label, encoding="utf-8")
    catalog = (
        (workspace["root"] / "payers.yaml")
        .read_text(encoding="utf-8")
        .replace(
            "coverage:\n",
            "  - {id: fda-x, file: label.html, doc_type: fda_label, format: html}\ncoverage:\n",
        )
    )
    (workspace["root"] / "payers.yaml").write_text(catalog, encoding="utf-8")
    sources = workspace["root"] / "sources.md"
    label_sha = _html_fingerprint(workspace["policies"] / "label.html")
    sources.write_text(
        sources.read_text(encoding="utf-8")
        + f"| Label | `label.html` | v1 | https://x.test/l | 2026-11-29 | `{label_sha}` |\n",
        encoding="utf-8",
    )
    base = _criteria_yaml().replace(
        "evidence_needed: [biomarker:MSI]}",
        "evidence_needed: [biomarker:MSI], defers_to: nccn, fda_label_ref: {document: fda-x, section: '1.9', text: 'LABEL_QUOTE'}}",
    )
    assert "LABEL_QUOTE" in base  # the stand-in reference really is in the file
    path = workspace["criteria"] / "doc-ok.yaml"
    path.write_text(
        base.replace("LABEL_QUOTE", "KEYTRUDA is indicated for MSI-H colorectal cancer"),
        encoding="utf-8",
    )
    assert _sync(workspace, clean_engine).criteria == {"doc-ok--pembrolizumab": "active"}
    path.write_text(
        base.replace("LABEL_QUOTE", "KEYTRUDA is indicated for all colorectal cancers"),
        encoding="utf-8",
    )
    assert _sync(workspace, clean_engine).criteria == {
        "doc-ok--pembrolizumab": "refused_quote_not_found"
    }


def test_blank_reviewer_is_refused_by_the_sync(
    workspace: dict[str, Path], clean_engine: Engine
) -> None:
    (workspace["criteria"] / "doc-ok.yaml").write_text(
        _criteria_yaml(reviewed_by='""'), encoding="utf-8"
    )
    assert _sync(workspace, clean_engine).criteria["doc-ok--pembrolizumab"].startswith("refused")


def _pa_list(
    document: str = "doc-ok",
    quote: str = "Must be MSI-H for J9271.",
    plan: str = "aetna-commercial",
) -> str:
    return f"""
plan: {plan}
document: {document}
bundle: per_drug
rules:
  - {{codes: [J9271], required: true, section: Policy, quote: "{quote}"}}
default: {{required: false, confidence: high, section: Policy, quote: "Must be MSI-H for J9271.", note: Not listed}}
"""


def _write_pa(ws: dict[str, Path], text: str, name: str = "aetna-commercial.yaml") -> None:
    (ws["pa"] / name).write_text(text, encoding="utf-8")


def test_verified_pa_list_is_loaded_with_its_rules(
    workspace: dict[str, Path], clean_engine: Engine
) -> None:
    _write_pa(workspace, _pa_list())
    assert _sync(workspace, clean_engine).pa_lists == {"aetna-commercial": "active"}
    with clean_engine.connect() as conn:
        rules = conn.execute(
            text(
                "SELECT matcher, required, quote FROM pa_requirement_rules"
                " WHERE plan_id='aetna-commercial' ORDER BY seq"
            )
        ).all()
        bundle = conn.execute(text("SELECT bundle FROM pa_requirement_sets")).scalar()
    assert [(r.matcher, r.required) for r in rules] == [("codes:J9271", True), ("default", False)]
    assert bundle == "per_drug"


def test_pa_list_with_a_non_verbatim_quote_is_refused(
    workspace: dict[str, Path], clean_engine: Engine
) -> None:
    _write_pa(workspace, _pa_list(quote="Every drug needs PA forever."))
    assert _sync(workspace, clean_engine).pa_lists == {
        "aetna-commercial": "refused_quote_not_found"
    }
    with clean_engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM pa_requirement_rules")).scalar() == 0


def test_pa_list_citing_a_tampered_document_is_refused(
    workspace: dict[str, Path], clean_engine: Engine
) -> None:
    _write_pa(workspace, _pa_list(document="doc-tampered"))
    assert _sync(workspace, clean_engine).pa_lists == {
        "aetna-commercial": "refused_document_not_current"
    }


def test_pa_list_for_an_unknown_plan_is_refused(
    workspace: dict[str, Path], clean_engine: Engine
) -> None:
    _write_pa(workspace, _pa_list(plan="cigna-commercial"), name="cigna-commercial.yaml")
    assert _sync(workspace, clean_engine).pa_lists == {"cigna-commercial": "refused_unknown_plan"}


def test_invalid_pa_list_is_refused_not_fatal(
    workspace: dict[str, Path], clean_engine: Engine
) -> None:
    _write_pa(workspace, "plan: aetna-commercial\nrules: oops\n")
    report = _sync(workspace, clean_engine)
    assert report.pa_lists == {"aetna-commercial": "refused_invalid"}
    assert report.documents["doc-ok"] == "current"


def test_pa_list_whose_codes_are_not_in_its_quote_is_refused(
    workspace: dict[str, Path], clean_engine: Engine
) -> None:
    _write_pa(workspace, _pa_list().replace("codes: [J9271]", "codes: [J9045]"))
    assert _sync(workspace, clean_engine).pa_lists == {
        "aetna-commercial": "refused_codes_not_in_quote"
    }


def test_pa_file_named_for_another_plan_is_refused(
    workspace: dict[str, Path], clean_engine: Engine
) -> None:
    _write_pa(workspace, _pa_list(), name="wrong-name.yaml")
    assert _sync(workspace, clean_engine).pa_lists == {"wrong-name": "refused_invalid"}


def test_pa_sync_twice_gives_the_same_rows(
    workspace: dict[str, Path], clean_engine: Engine
) -> None:
    _write_pa(workspace, _pa_list())

    def rows() -> list[tuple[object, ...]]:
        with clean_engine.connect() as conn:
            return [
                tuple(r)
                for r in conn.execute(
                    text("SELECT * FROM pa_requirement_rules ORDER BY plan_id, seq")
                )
            ]

    _sync(workspace, clean_engine)
    first = rows()
    _sync(workspace, clean_engine)
    assert rows() == first and len(first) == 2


# Task 4, AC8–AC10: the sync checks each quote against the criterion's own document.

SUMMARY_HTML = (
    "<html><body><main><h2>Preferred products</h2>"
    "<p>Mvasi and Alymsys are preferred for commercial members.</p></main></body></html>"
)


def _add_summary_document(ws: dict[str, Path]) -> None:
    """Register a second current document, doc-summary, whose text is SUMMARY_HTML."""
    (ws["policies"] / "summary.html").write_text(SUMMARY_HTML, encoding="utf-8")
    catalog_path = ws["root"] / "payers.yaml"
    catalog_path.write_text(
        catalog_path.read_text(encoding="utf-8").replace(
            "coverage:\n",
            "  - {id: doc-summary, file: summary.html, payer: aetna, doc_type: criteria_policy,"
            " format: html}\ncoverage:\n",
        ),
        encoding="utf-8",
    )
    sources = ws["root"] / "sources.md"
    summary_sha = _html_fingerprint(ws["policies"] / "summary.html")
    sources.write_text(
        sources.read_text(encoding="utf-8")
        + f"| Summary | `summary.html` | v1 | https://x.test/s | 2026-11-29 | `{summary_sha}` |\n",
        encoding="utf-8",
    )


def _criteria_with(
    ws: dict[str, Path], extra: str, quote: str = "Must be MSI-H for J9271."
) -> None:
    """A reviewed criteria file whose criterion c1 also has the given extra flow-mapping fields."""
    base = _criteria_yaml(quote=quote)
    text = base.replace(
        "evidence_needed: [biomarker:MSI]}", f"evidence_needed: [biomarker:MSI], {extra}}}"
    )
    assert text != base
    (ws["criteria"] / "doc-ok.yaml").write_text(text, encoding="utf-8")


def test_ac8_quote_only_in_the_cited_document_is_active(
    workspace: dict[str, Path], clean_engine: Engine
) -> None:
    _add_summary_document(workspace)
    _criteria_with(
        workspace, "document: doc-summary", quote="Mvasi and Alymsys are preferred for commercial"
    )
    assert _sync(workspace, clean_engine).criteria == {"doc-ok--pembrolizumab": "active"}


def test_ac8_quote_only_in_the_policy_is_refused_when_another_document_is_cited(
    workspace: dict[str, Path], clean_engine: Engine
) -> None:
    _add_summary_document(workspace)
    _criteria_with(workspace, "document: doc-summary")  # quote is in ok.html, not summary.html
    assert _sync(workspace, clean_engine).criteria == {
        "doc-ok--pembrolizumab": "refused_quote_not_found"
    }


def test_ac8_unknown_cited_document_is_refused(
    workspace: dict[str, Path], clean_engine: Engine
) -> None:
    _criteria_with(workspace, "document: no-such-document")
    report = _sync(workspace, clean_engine, demo=True)
    assert report.criteria == {"doc-ok--pembrolizumab": "refused_quote_not_found"}
    with clean_engine.connect() as conn:
        active = conn.execute(
            text("SELECT active FROM criteria_sets WHERE id='doc-ok--pembrolizumab'")
        ).scalar()
    assert active is False


def test_ac8_cited_document_that_is_not_current_is_refused(
    workspace: dict[str, Path], clean_engine: Engine
) -> None:
    _criteria_with(workspace, "document: doc-tampered")  # same text as ok.html, but hash mismatch
    assert _sync(workspace, clean_engine).criteria == {
        "doc-ok--pembrolizumab": "refused_quote_not_found"
    }


def test_ac9_verbatim_human_review_if_is_active(
    workspace: dict[str, Path], clean_engine: Engine
) -> None:
    _criteria_with(workspace, 'human_review_if: "Must be MSI-H for J9271."')
    assert _sync(workspace, clean_engine).criteria == {"doc-ok--pembrolizumab": "active"}


def test_ac9_paraphrased_human_review_if_is_refused_even_with_demo_switch(
    workspace: dict[str, Path], clean_engine: Engine
) -> None:
    _criteria_with(workspace, 'human_review_if: "Must be MSI-H or dMMR for J9271."')
    assert _sync(workspace, clean_engine, demo=True).criteria == {
        "doc-ok--pembrolizumab": "refused_quote_not_found"
    }


def test_ac9_human_review_if_is_checked_against_the_cited_document(
    workspace: dict[str, Path], clean_engine: Engine
) -> None:
    _add_summary_document(workspace)
    # text is in summary.html; the exception is only in ok.html (the file's policy).
    _criteria_with(
        workspace,
        'document: doc-summary, human_review_if: "Must be MSI-H for J9271."',
        quote="Mvasi and Alymsys are preferred for commercial",
    )
    assert _sync(workspace, clean_engine).criteria == {
        "doc-ok--pembrolizumab": "refused_quote_not_found"
    }


def test_ac9_empty_human_review_if_is_refused_as_invalid(
    workspace: dict[str, Path], clean_engine: Engine
) -> None:
    _criteria_with(workspace, 'human_review_if: ""')
    assert _sync(workspace, clean_engine, demo=True).criteria == {
        "doc-ok--pembrolizumab": "refused_invalid"
    }


def test_ac10_caution_not_in_the_policy_stays_active(
    workspace: dict[str, Path], clean_engine: Engine
) -> None:
    _criteria_with(workspace, 'caution: "Reviewer note: confirm the test date with the lab."')
    assert _sync(workspace, clean_engine).criteria == {"doc-ok--pembrolizumab": "active"}


# Reviewer finding (2026-11-30): a criterion may cite only its own payer's policy or drug list.


def _retag_summary(ws: dict[str, Path], old: str, new: str) -> None:
    """Change the doc-summary catalog entry (e.g. its payer or doc_type)."""
    catalog_path = ws["root"] / "payers.yaml"
    text = catalog_path.read_text(encoding="utf-8")
    assert old in text
    catalog_path.write_text(text.replace(old, new), encoding="utf-8")


QUOTE_IN_SUMMARY = "Mvasi and Alymsys are preferred for commercial"


def test_citing_an_fda_label_as_policy_is_refused(
    workspace: dict[str, Path], clean_engine: Engine
) -> None:
    _add_summary_document(workspace)
    _retag_summary(
        workspace,
        "payer: aetna, doc_type: criteria_policy, format: html}\ncoverage",
        "payer: aetna, doc_type: fda_label, format: html}\ncoverage",
    )
    _criteria_with(workspace, "document: doc-summary", quote=QUOTE_IN_SUMMARY)
    report = _sync(workspace, clean_engine, demo=True)
    assert report.criteria == {"doc-ok--pembrolizumab": "refused_invalid_citation"}


def test_citing_another_payers_document_is_refused(
    workspace: dict[str, Path], clean_engine: Engine
) -> None:
    _add_summary_document(workspace)
    _retag_summary(
        workspace,
        "payers:\n",
        "payers:\n  - id: uhc\n    name: UHC\n"
        "    plans: [{id: uhc-commercial, plan_type: commercial, name: UHC, supported: true}]\n",
    )
    _retag_summary(
        workspace,
        "{id: doc-summary, file: summary.html, payer: aetna,",
        "{id: doc-summary, file: summary.html, payer: uhc,",
    )
    _criteria_with(workspace, "document: doc-summary", quote=QUOTE_IN_SUMMARY)
    report = _sync(workspace, clean_engine, demo=True)
    assert report.criteria == {"doc-ok--pembrolizumab": "refused_invalid_citation"}


def test_citing_the_same_payers_drug_list_is_allowed(
    workspace: dict[str, Path], clean_engine: Engine
) -> None:
    _add_summary_document(workspace)
    _retag_summary(
        workspace,
        "payer: aetna, doc_type: criteria_policy, format: html}\ncoverage",
        "payer: aetna, doc_type: preferred_drug_list, format: html}\ncoverage",
    )
    _criteria_with(workspace, "document: doc-summary", quote=QUOTE_IN_SUMMARY)
    assert _sync(workspace, clean_engine).criteria == {"doc-ok--pembrolizumab": "active"}
