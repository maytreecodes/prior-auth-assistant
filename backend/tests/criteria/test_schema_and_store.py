from pathlib import Path

import pytest

from app.adapters.criteria.file_store import FileCriteriaStore
from app.domain.criteria import (
    CriteriaNotFound,
    IncompleteReview,
    InvalidCriteria,
    UnreviewedCriteria,
)
from tests.criteria.conftest import VALID, write

REVIEWED = VALID.replace("reviewed_by: null", "reviewed_by: maitri").replace(
    "reviewed_on: null", "reviewed_on: 2026-11-30"
)


def test_reviewed_file_loads(criteria_dir: Path) -> None:
    write(criteria_dir, REVIEWED)
    loaded = FileCriteriaStore(criteria_dir, demo_allow_unreviewed=False).load(
        "aetna-cpb-0890", "pembrolizumab"
    )
    assert loaded.unreviewed is False
    assert loaded.criteria.drug == "pembrolizumab"
    assert [i.id for i in loaded.criteria.indications] == ["nsclc-nonsquamous-combo", "crc-msi-h"]
    assert loaded.criteria.exclusions[0].id == "I.B"
    assert len(loaded.file_sha256) == 64


def test_unreviewed_file_is_refused(criteria_dir: Path) -> None:
    write(criteria_dir, VALID)
    with pytest.raises(UnreviewedCriteria):
        FileCriteriaStore(criteria_dir, demo_allow_unreviewed=False).load(
            "aetna-cpb-0890", "pembrolizumab"
        )


def test_demo_switch_loads_unreviewed_and_tags_it(criteria_dir: Path) -> None:
    write(criteria_dir, VALID)
    loaded = FileCriteriaStore(criteria_dir, demo_allow_unreviewed=True).load(
        "aetna-cpb-0890", "pembrolizumab"
    )
    assert loaded.unreviewed is True


@pytest.mark.parametrize(
    "text",
    [
        VALID.replace("reviewed_by: null", "reviewed_by: maitri"),
        VALID.replace("reviewed_on: null", "reviewed_on: 2026-11-30"),
    ],
)
def test_half_a_review_is_refused_even_with_demo_switch(criteria_dir: Path, text: str) -> None:
    write(criteria_dir, text)
    with pytest.raises(IncompleteReview):
        FileCriteriaStore(criteria_dir, demo_allow_unreviewed=True).load(
            "aetna-cpb-0890", "pembrolizumab"
        )


def test_missing_file(criteria_dir: Path) -> None:
    with pytest.raises(CriteriaNotFound):
        FileCriteriaStore(criteria_dir, demo_allow_unreviewed=False).load(
            "aetna-cpb-0890", "pembrolizumab"
        )


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ('        section: "II.H"\n', ""),  # criterion missing a section
        ("        evidence_needed: [biomarker:MSI]\n", ""),  # missing evidence_needed
        ("      - id: II.U.1-drivers", "      - id: II.U.1.c"),  # duplicate criterion id
        ("      cancer: crc", "      cancer: melanoma"),  # out-of-scope cancer
        ("evidence_needed: [prior_therapy]", "evidence_needed: [Prior Therapy!]"),  # bad tag
        ("open_questions: []", "open_questions: []\nsurprise_field: 1"),  # unknown key
        ("hcpcs: [J9271, J9277]", "hcpcs: [J927]"),  # malformed code
    ],
)
def test_invalid_files_are_rejected(criteria_dir: Path, old: str, new: str) -> None:
    assert old in REVIEWED
    write(criteria_dir, REVIEWED.replace(old, new))
    with pytest.raises(InvalidCriteria):
        FileCriteriaStore(criteria_dir, demo_allow_unreviewed=False).load(
            "aetna-cpb-0890", "pembrolizumab"
        )


def test_policy_id_must_match_the_file_requested(criteria_dir: Path) -> None:
    write(criteria_dir, REVIEWED.replace("policy_id: aetna-cpb-0890", "policy_id: other"))
    with pytest.raises(InvalidCriteria, match="policy_id"):
        FileCriteriaStore(criteria_dir, demo_allow_unreviewed=False).load(
            "aetna-cpb-0890", "pembrolizumab"
        )


def test_fda_label_ref_requires_defers_to(criteria_dir: Path) -> None:
    text = REVIEWED.replace(
        "        evidence_needed: [biomarker:MSI]\n",
        "        evidence_needed: [biomarker:MSI]\n"
        "        fda_label_ref: {document: fda-label-pembrolizumab, section: '1.9', text: 'x'}\n",
    )
    write(criteria_dir, text)
    with pytest.raises(InvalidCriteria, match="defers_to"):
        FileCriteriaStore(criteria_dir, demo_allow_unreviewed=False).load(
            "aetna-cpb-0890", "pembrolizumab"
        )


def test_malformed_yaml_is_invalid(criteria_dir: Path) -> None:
    write(criteria_dir, "policy_id: [unclosed\n")
    with pytest.raises(InvalidCriteria):
        FileCriteriaStore(criteria_dir, demo_allow_unreviewed=False).load(
            "aetna-cpb-0890", "pembrolizumab"
        )


def test_drug_must_match_the_file_requested(criteria_dir: Path) -> None:
    write(criteria_dir, REVIEWED.replace("drug: pembrolizumab", "drug: bevacizumab"))
    with pytest.raises(InvalidCriteria, match="drug"):
        FileCriteriaStore(criteria_dir, demo_allow_unreviewed=False).load(
            "aetna-cpb-0890", "pembrolizumab"
        )


def test_one_policy_document_can_have_a_file_per_drug(criteria_dir: Path) -> None:
    write(criteria_dir, REVIEWED)
    bev = REVIEWED.replace("drug: pembrolizumab", "drug: bevacizumab").replace(
        "hcpcs: [J9271, J9277]", "hcpcs: [J9035]"
    )
    write(criteria_dir, bev, name="aetna-cpb-0890--bevacizumab.yaml")
    store = FileCriteriaStore(criteria_dir, demo_allow_unreviewed=False)
    assert store.load("aetna-cpb-0890", "bevacizumab").criteria.hcpcs == ("J9035",)
    assert store.load("aetna-cpb-0890", "pembrolizumab").criteria.drug == "pembrolizumab"


@pytest.mark.parametrize("blank", ['""', "'   '"])
def test_blank_reviewer_is_not_a_review(criteria_dir: Path, blank: str) -> None:
    text = VALID.replace("reviewed_by: null", f"reviewed_by: {blank}").replace(
        "reviewed_on: null", "reviewed_on: 2026-11-30"
    )
    write(criteria_dir, text)
    with pytest.raises((IncompleteReview, InvalidCriteria)):
        FileCriteriaStore(criteria_dir, demo_allow_unreviewed=True).load(
            "aetna-cpb-0890", "pembrolizumab"
        )


def test_file_changed_after_sync_is_refused_when_approved_hashes_given(criteria_dir: Path) -> None:
    path = write(criteria_dir, REVIEWED)
    import hashlib

    approved = {"aetna-cpb-0890--pembrolizumab": hashlib.sha256(path.read_bytes()).hexdigest()}
    store = FileCriteriaStore(criteria_dir, demo_allow_unreviewed=False, approved_hashes=approved)
    assert store.load("aetna-cpb-0890", "pembrolizumab").unreviewed is False
    write(criteria_dir, REVIEWED.replace("Exclusions", "Exclusions "))  # edited after the sync
    path.write_text(REVIEWED + "\n# edited\n", encoding="utf-8")
    with pytest.raises(InvalidCriteria, match="sync"):
        store.load("aetna-cpb-0890", "pembrolizumab")


def test_criteria_not_approved_by_the_sync_are_refused(criteria_dir: Path) -> None:
    write(criteria_dir, REVIEWED)
    store = FileCriteriaStore(criteria_dir, demo_allow_unreviewed=False, approved_hashes={})
    with pytest.raises(InvalidCriteria, match="sync"):
        store.load("aetna-cpb-0890", "pembrolizumab")


def test_evidence_alternatives_express_or_within_an_all_of_list(criteria_dir: Path) -> None:
    text = REVIEWED.replace(
        "        evidence_needed: [biomarker:MSI]\n",
        "        evidence_needed: [diagnosis, 'biomarker:MSI|biomarker:MMR']\n",
    )
    write(criteria_dir, text)
    criteria = (
        FileCriteriaStore(criteria_dir, demo_allow_unreviewed=False)
        .load("aetna-cpb-0890", "pembrolizumab")
        .criteria
    )
    by_id = {c.id: c for c in criteria.all_criteria()}
    assert by_id["II.H"].evidence_groups == (("diagnosis",), ("biomarker:MSI", "biomarker:MMR"))
    assert by_id["I.B"].evidence_groups == (("prior_therapy",),)


def test_bad_alternative_tag_is_rejected(criteria_dir: Path) -> None:
    write(
        criteria_dir,
        REVIEWED.replace("evidence_needed: [prior_therapy]", "evidence_needed: ['prior_therapy|']"),
    )
    with pytest.raises(InvalidCriteria):
        FileCriteriaStore(criteria_dir, demo_allow_unreviewed=False).load(
            "aetna-cpb-0890", "pembrolizumab"
        )
