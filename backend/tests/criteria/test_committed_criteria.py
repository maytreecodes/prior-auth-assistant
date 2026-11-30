"""Checks on the committed data/criteria/ files that run in CI (the verbatim-quote check needs the
gitignored policy files, so it runs in the registry sync and scripts/check_criteria.py)."""

from pathlib import Path

import pytest
import yaml

from app.adapters.criteria.file_store import FileCriteriaStore
from app.config import REPO_ROOT
from app.domain.criteria import CaseFacts, select_indication
from app.registry.catalog import load_catalog

CRITERIA_DIR = REPO_ROOT / "data" / "criteria"
FILES = sorted(CRITERIA_DIR.glob("*.yaml"))


def review_marks(path: Path) -> dict[str, str]:
    """The sign-off fields that are set in a criteria file (empty when it is unreviewed)."""
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return {k: str(raw[k]) for k in ("reviewed_by", "reviewed_on") if raw.get(k) is not None}


def _load(path: Path):  # type: ignore[no-untyped-def]
    policy_id, drug = path.stem.split("--")
    return FileCriteriaStore(CRITERIA_DIR, demo_allow_unreviewed=True).load(policy_id, drug)


def test_there_is_a_criteria_file_for_every_coverage_row() -> None:
    catalog = load_catalog()
    expected = {f"{c.document}--{c.drug}.yaml" for c in catalog.coverage}
    assert expected == {p.name for p in FILES}


@pytest.mark.parametrize("path", FILES, ids=[p.name for p in FILES])
def test_committed_file_is_schema_valid_and_matches_its_name(path: Path) -> None:
    loaded = _load(path)
    catalog = load_catalog()
    drug = catalog.drug_for_code(loaded.criteria.hcpcs[0])
    assert drug is not None
    assert drug.id == loaded.criteria.drug
    assert catalog.document(loaded.criteria.policy_id).doc_type == "criteria_policy"


@pytest.mark.parametrize("name", [p.name for p in FILES if p.name.startswith("uhc-")])
def test_uhc_diagnosis_criteria_defer_to_nccn_with_an_fda_label_stand_in(name: str) -> None:
    criteria = _load(CRITERIA_DIR / name).criteria
    catalog = load_catalog()
    for indication in criteria.indications:
        deferring = [c for c in indication.criteria if c.defers_to == "nccn"]
        assert deferring, indication.id
        for criterion in deferring:
            assert criterion.fda_label_ref is not None
            assert catalog.document(criterion.fda_label_ref.document).doc_type == "fda_label"


def test_uhc_bevacizumab_prefers_mvasi_over_avastin() -> None:
    criteria = _load(CRITERIA_DIR / "uhc-oncology-medication--bevacizumab.yaml").criteria
    assert criteria.product_criteria
    for rule in criteria.product_criteria:
        assert rule.preferred_products == ("Q5107",)
        assert "J9035" in rule.applies_to_products


def test_demo_case_regimens_select_the_expected_indications() -> None:
    aetna_pembro = _load(CRITERIA_DIR / "aetna-cpb-0890--pembrolizumab.yaml").criteria
    nsclc = CaseFacts(
        "nsclc", "nonsquamous", {"pembrolizumab", "carboplatin", "pemetrexed"}, "pembrolizumab"
    )
    assert select_indication(aetna_pembro, nsclc).id.startswith("nsclc")
    crc = CaseFacts("crc", None, {"pembrolizumab"}, "pembrolizumab")
    assert select_indication(aetna_pembro, crc).id.startswith("crc")
    uhc_bev = _load(CRITERIA_DIR / "uhc-oncology-medication--bevacizumab.yaml").criteria
    folfox = CaseFacts(
        "crc", None, {"bevacizumab", "oxaliplatin", "fluorouracil", "leucovorin"}, "bevacizumab"
    )
    assert select_indication(uhc_bev, folfox).id == "crc"


# Task 4, AC6: every committed criteria file is signed off by Maitri. Claude never sets
# reviewed_by / reviewed_on (CLAUDE.md). Maitri signed all six on 2026-11-30; a new or
# re-extracted file must be re-signed, and she updates this expectation when she does.


@pytest.mark.parametrize("path", FILES, ids=[p.name for p in FILES])
def test_ac6_committed_criteria_are_signed_off_by_maitri(path: Path) -> None:
    marked = review_marks(path)
    assert marked == {"reviewed_by": "maitri", "reviewed_on": "2026-11-30"}, (
        f"{path.name} has sign-off {marked}. Only Maitri signs criteria off; "
        "she updates this test in her sign-off commit."
    )


def test_ac6_a_file_marked_reviewed_is_caught(tmp_path: Path) -> None:
    signed = tmp_path / "x--y.yaml"
    signed.write_text("policy_id: x\nreviewed_by: someone\nreviewed_on: 2026-11-29\n", "utf-8")
    assert review_marks(signed) == {"reviewed_by": "someone", "reviewed_on": "2026-11-29"}
    half = tmp_path / "x--z.yaml"
    half.write_text("policy_id: x\nreviewed_by: null\nreviewed_on: 2026-11-29\n", "utf-8")
    assert review_marks(half) == {"reviewed_on": "2026-11-29"}


# Task 4, AC7: Keytruda Qlex (J9277) is its own catalog drug with its own criteria files.

QLEX_FILES = (
    "aetna-cpb-0890--pembrolizumab-qlex.yaml",
    "uhc-oncology-medication--pembrolizumab-qlex.yaml",
)
PEMBRO_FILES = (
    "aetna-cpb-0890--pembrolizumab.yaml",
    "uhc-oncology-medication--pembrolizumab.yaml",
)


def test_ac7_j9277_resolves_to_pembrolizumab_qlex_and_j9271_to_pembrolizumab() -> None:
    catalog = load_catalog()
    qlex = catalog.drug_for_code("J9277")
    keytruda = catalog.drug_for_code("J9271")
    assert qlex is not None and qlex.id == "pembrolizumab-qlex"
    assert keytruda is not None and keytruda.id == "pembrolizumab"


def test_ac7_both_payers_have_a_coverage_row_for_pembrolizumab_qlex() -> None:
    catalog = load_catalog()
    assert catalog.covering_document("aetna-commercial", "pembrolizumab-qlex") == "aetna-cpb-0890"
    assert (
        catalog.covering_document("uhc-commercial", "pembrolizumab-qlex")
        == "uhc-oncology-medication"
    )


@pytest.mark.parametrize("name", QLEX_FILES)
def test_ac7_each_qlex_file_lists_only_j9277(name: str) -> None:
    assert (CRITERIA_DIR / name).is_file(), f"{name} is missing"
    criteria = _load(CRITERIA_DIR / name).criteria
    assert criteria.drug == "pembrolizumab-qlex"
    assert criteria.hcpcs == ("J9277",)


@pytest.mark.parametrize("name", PEMBRO_FILES)
def test_ac7_no_pembrolizumab_file_lists_j9277(name: str) -> None:
    criteria = _load(CRITERIA_DIR / name).criteria
    assert "J9277" not in criteria.hcpcs
    assert "J9271" in criteria.hcpcs


def test_ac7_uhc_qlex_stand_in_cites_a_label_other_than_the_keytruda_iv_label() -> None:
    criteria = _load(CRITERIA_DIR / "uhc-oncology-medication--pembrolizumab-qlex.yaml").criteria
    catalog = load_catalog()
    refs = [c.fda_label_ref for c in criteria.all_criteria() if c.fda_label_ref is not None]
    assert refs
    for ref in refs:
        assert catalog.document(ref.document).doc_type == "fda_label"
        assert ref.document != "fda-label-pembrolizumab"


# Task 4, AC8: every `document` a committed criterion cites is a catalog document (the quote check
# itself needs the gitignored sources and runs in the sync and scripts/check_criteria.py).


@pytest.mark.parametrize("path", FILES, ids=[p.name for p in FILES])
def test_ac8_every_cited_document_is_in_the_catalog(path: Path) -> None:
    known = {d.id for d in load_catalog().documents}
    for criterion in _load(path).criteria.all_criteria():
        if criterion.document is not None:
            assert criterion.document in known, f"{path.name}: {criterion.id}"


# Task 4, AC11: Aetna's preferred bevacizumab products, from the Clinical Program Summary.


def test_ac11_aetna_bevacizumab_product_criteria_cite_the_program_summary() -> None:
    criteria = _load(CRITERIA_DIR / "aetna-cpb-0685--bevacizumab.yaml").criteria
    assert criteria.product_criteria
    assert {d.id for d in load_catalog().documents} >= {"aetna-clinical-program-summary"}
    for rule in criteria.product_criteria:
        assert rule.document == "aetna-clinical-program-summary", rule.id


def test_ac11_aetna_bevacizumab_prefers_mvasi_and_alymsys_for_the_four_non_preferred() -> None:
    criteria = _load(CRITERIA_DIR / "aetna-cpb-0685--bevacizumab.yaml").criteria
    assert criteria.product_criteria
    for rule in criteria.product_criteria:
        assert set(rule.preferred_products) >= {"Q5107", "Q5126"}, rule.id
        assert not set(rule.applies_to_products) & {"Q5107", "Q5126"}, rule.id
    covered = {code for rule in criteria.product_criteria for code in rule.applies_to_products}
    assert covered == {"J9035", "Q5118", "Q5129", "Q5160"}  # the summary's non-preferred codes
