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


# Task 4, AC6: the committed criteria stay unreviewed until Maitri signs them off. Claude never
# sets reviewed_by / reviewed_on (CLAUDE.md). When Maitri signs a file off, she updates the
# expectation below in the same commit.


@pytest.mark.parametrize("path", FILES, ids=[p.name for p in FILES])
def test_ac6_committed_criteria_stay_unreviewed_until_maitri_signs_off(path: Path) -> None:
    marked = review_marks(path)
    assert marked == {}, (
        f"{path.name} is marked reviewed ({marked}). Only Maitri signs criteria off; "
        "she updates this test in her sign-off commit."
    )


def test_ac6_a_file_marked_reviewed_is_caught(tmp_path: Path) -> None:
    signed = tmp_path / "x--y.yaml"
    signed.write_text("policy_id: x\nreviewed_by: someone\nreviewed_on: 2026-11-29\n", "utf-8")
    assert review_marks(signed) == {"reviewed_by": "someone", "reviewed_on": "2026-11-29"}
    half = tmp_path / "x--z.yaml"
    half.write_text("policy_id: x\nreviewed_by: null\nreviewed_on: 2026-11-29\n", "utf-8")
    assert review_marks(half) == {"reviewed_on": "2026-11-29"}
