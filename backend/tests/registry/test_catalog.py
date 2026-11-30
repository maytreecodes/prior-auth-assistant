from pathlib import Path

import pytest

from app.registry.catalog import CatalogError, load_catalog

BASE = """
payers:
  - id: aetna
    name: Aetna
    plans: [{id: aetna-commercial, plan_type: commercial, name: Aetna Commercial, supported: true}]
drugs:
  - id: pembrolizumab
    drug_class: PD-1 inhibitor
    role: target
    products: [{name: Keytruda, hcpcs: J9271}, {name: Keytruda Qlex, hcpcs: J9277}]
  - id: carboplatin
    drug_class: chemo
    role: backbone
    products: [{name: carboplatin, hcpcs: J9045}]
documents:
  - {id: aetna-cpb-0890, file: a.html, payer: aetna, doc_type: criteria_policy, format: html}
coverage:
  - {plan: aetna-commercial, drug: pembrolizumab, document: aetna-cpb-0890}
"""


def _write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "payers.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_loads_payers_plans_drugs_documents_and_coverage(tmp_path: Path) -> None:
    catalog = load_catalog(_write(tmp_path, BASE))
    assert [p.id for p in catalog.payers] == ["aetna"]
    assert catalog.plan("aetna-commercial").payer_id == "aetna"
    assert catalog.drug_for_code("J9277").id == "pembrolizumab"
    assert catalog.product_for_code("J9277").name == "Keytruda Qlex"
    assert catalog.document("aetna-cpb-0890").payer == "aetna"
    assert catalog.covering_document("aetna-commercial", "pembrolizumab") == "aetna-cpb-0890"
    assert catalog.covering_document("aetna-commercial", "carboplatin") is None


def test_code_lookup_normalises_case_and_whitespace(tmp_path: Path) -> None:
    catalog = load_catalog(_write(tmp_path, BASE))
    assert catalog.drug_for_code(" j9271 ").id == "pembrolizumab"


@pytest.mark.parametrize("code", ["J9999", "", "J92", "XYZ"])
def test_unknown_or_malformed_code_returns_none(tmp_path: Path, code: str) -> None:
    catalog = load_catalog(_write(tmp_path, BASE))
    assert catalog.drug_for_code(code) is None


def test_same_code_on_two_drugs_is_rejected(tmp_path: Path) -> None:
    text = BASE.replace("{name: carboplatin, hcpcs: J9045}", "{name: carboplatin, hcpcs: J9271}")
    with pytest.raises(CatalogError, match="J9271"):
        load_catalog(_write(tmp_path, text))


def test_duplicate_code_within_a_drug_is_rejected(tmp_path: Path) -> None:
    text = BASE.replace("hcpcs: J9277", "hcpcs: J9271")
    with pytest.raises(CatalogError, match="J9271"):
        load_catalog(_write(tmp_path, text))


@pytest.mark.parametrize("bad", ["J927", "9271", "J92711", "K9271"])
def test_malformed_hcpcs_in_config_is_rejected(tmp_path: Path, bad: str) -> None:
    with pytest.raises(CatalogError):
        load_catalog(_write(tmp_path, BASE.replace("hcpcs: J9045", f"hcpcs: {bad}")))


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("plan: aetna-commercial, drug", "plan: nope, drug"),
        ("drug: pembrolizumab, document", "drug: nope, document"),
        ("document: aetna-cpb-0890}", "document: nope}"),
    ],
)
def test_coverage_must_reference_known_ids(tmp_path: Path, old: str, new: str) -> None:
    with pytest.raises(CatalogError, match="nope"):
        load_catalog(_write(tmp_path, BASE.replace(old, new)))


def test_document_payer_must_exist(tmp_path: Path) -> None:
    with pytest.raises(CatalogError, match="ghost"):
        load_catalog(
            _write(tmp_path, BASE.replace("payer: aetna, doc_type", "payer: ghost, doc_type"))
        )


def test_missing_file_is_a_clear_error(tmp_path: Path) -> None:
    with pytest.raises(CatalogError, match="not found"):
        load_catalog(tmp_path / "missing.yaml")


def test_repo_catalog_is_valid_and_has_the_scoped_drugs() -> None:
    catalog = load_catalog()
    assert catalog.drug_for_code("J9035").id == "bevacizumab"
    assert catalog.product_for_code("Q5107").name == "Mvasi"
    assert catalog.product_for_code("Q5107").biosimilar is True
    assert catalog.covering_document("uhc-commercial", "bevacizumab") == "uhc-oncology-medication"
    assert catalog.covering_document("medicare-traditional", "bevacizumab") is None
    assert {d.role for d in catalog.drugs} == {"target", "backbone"}


@pytest.mark.parametrize(
    ("old", "new", "dup"),
    [
        ("  - id: carboplatin\n", "  - id: pembrolizumab\n", "pembrolizumab"),
        (
            "coverage:\n",
            "  - {id: aetna-cpb-0890, file: b.html, payer: aetna, doc_type: pa_list, format: html}\ncoverage:\n",
            "aetna-cpb-0890",
        ),
        (
            "coverage:\n  - {plan: aetna-commercial, drug: pembrolizumab, document: aetna-cpb-0890}\n",
            "coverage:\n  - {plan: aetna-commercial, drug: pembrolizumab, document: aetna-cpb-0890}\n"
            "  - {plan: aetna-commercial, drug: pembrolizumab, document: aetna-cpb-0890}\n",
            "aetna-commercial",
        ),
    ],
)
def test_duplicate_ids_are_rejected(tmp_path: Path, old: str, new: str, dup: str) -> None:
    assert old in BASE
    with pytest.raises(CatalogError, match=dup):
        load_catalog(_write(tmp_path, BASE.replace(old, new)))


def test_duplicate_plan_id_across_payers_is_rejected(tmp_path: Path) -> None:
    text = BASE.replace(
        "drugs:\n",
        "  - id: other\n    name: Other\n    plans: [{id: aetna-commercial, plan_type: commercial, name: X, supported: true}]\ndrugs:\n",
    )
    with pytest.raises(CatalogError, match="aetna-commercial"):
        load_catalog(_write(tmp_path, text))
