"""Checks on the committed data/criteria/ files that run in CI (the verbatim-quote check needs the
gitignored policy files, so it runs in the registry sync and scripts/check_criteria.py)."""

from pathlib import Path

import pytest

from app.adapters.criteria.file_store import FileCriteriaStore
from app.config import REPO_ROOT
from app.domain.criteria import CaseFacts, select_indication
from app.registry.catalog import load_catalog

CRITERIA_DIR = REPO_ROOT / "data" / "criteria"
FILES = sorted(CRITERIA_DIR.glob("*.yaml"))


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
