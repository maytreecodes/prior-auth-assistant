"""Task 4, AC8–AC10: the optional criterion fields `document`, `human_review_if` and `caution`,
and which document each quote is checked against (`quote_checks`)."""

from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from app.adapters.criteria.file_store import FileCriteriaStore
from app.domain.criteria import (
    CriteriaSet,
    Criterion,
    InvalidCriteria,
    ProductCriterion,
    quote_checks,
    quote_found,
    unverified_quotes,
)
from tests.criteria.conftest import DOCUMENT_TEXT, VALID, write

# A second, synthetic catalog document (e.g. a payer's preferred-drug summary).
OTHER_DOC_ID = "aetna-clinical-program-summary"
OTHER_DOC_TEXT = """Preferred products
Mvasi and Alymsys are the preferred bevacizumab products for commercial members.
A trial of a preferred product is required unless the member has a documented intolerance.
"""
DOCS = {"aetna-cpb-0890": DOCUMENT_TEXT, OTHER_DOC_ID: OTHER_DOC_TEXT}

MSI_LINE = (
    '        text: "microsatellite instability-high (MSI-H) or mismatch repair deficient (dMMR)"\n'
)


def _with_extra(field_lines: str) -> CriteriaSet:
    """VALID with extra fields added to criterion II.H (the CRC criterion)."""
    text = VALID.replace(MSI_LINE, MSI_LINE + field_lines)
    assert text != VALID  # the anchor really is in the fixture
    return CriteriaSet.model_validate(yaml.safe_load(text))


def _criterion(criteria: CriteriaSet, criterion_id: str) -> Criterion:
    return next(c for c in criteria.all_criteria() if c.id == criterion_id)


def _failing(criteria: CriteriaSet, docs: dict[str, str]) -> list[str]:
    """Criterion ids with a quote not verbatim in its own document (unknown document fails)."""
    return [
        q.criterion_id
        for q in quote_checks(criteria)
        if q.document_id not in docs or not quote_found(q.text, docs[q.document_id])
    ]


def _verbatim_only() -> CriteriaSet:
    """VALID minus the paraphrased II.U.1-drivers criterion, so every quote passes by default."""
    data = yaml.safe_load(VALID)
    combo = data["indications"][0]
    combo["criteria"] = [c for c in combo["criteria"] if c["id"] != "II.U.1-drivers"]
    criteria = CriteriaSet.model_validate(data)
    assert _failing(criteria, DOCS) == []
    return criteria


def _set_field(criteria: CriteriaSet, criterion_id: str, **fields: object) -> CriteriaSet:
    data = criteria.model_dump(mode="json")
    for indication in data["indications"]:
        for c in indication["criteria"]:
            if c["id"] == criterion_id:
                c.update(fields)
    return CriteriaSet.model_validate(data)


# --- AC8: a criterion can cite its own document -------------------------------------------------


def test_ac8_document_field_loads_and_defaults_to_none() -> None:
    criteria = _with_extra(f"        document: {OTHER_DOC_ID}\n")
    assert _criterion(criteria, "II.H").document == OTHER_DOC_ID
    assert _criterion(criteria, "I.B").document is None


def test_ac8_quote_checks_use_the_criterion_document_when_given() -> None:
    criteria = _with_extra(f"        document: {OTHER_DOC_ID}\n")
    checks = {(q.criterion_id, q.text): q.document_id for q in quote_checks(criteria)}
    ii_h = _criterion(criteria, "II.H")
    assert checks[("II.H", ii_h.text)] == OTHER_DOC_ID


def test_ac8_quote_checks_use_the_policy_when_document_is_omitted() -> None:
    criteria = CriteriaSet.model_validate(yaml.safe_load(VALID))
    checks = quote_checks(criteria)
    assert {q.criterion_id for q in checks} == {c.id for c in criteria.all_criteria()}
    assert {q.document_id for q in checks} == {"aetna-cpb-0890"}
    for q in checks:
        assert q.text == _criterion(criteria, q.criterion_id).text


def test_ac8_quote_only_in_the_cited_document_passes() -> None:
    quote = "Mvasi and Alymsys are the preferred bevacizumab products"
    criteria = _set_field(_verbatim_only(), "II.H", text=quote, document=OTHER_DOC_ID)
    assert not quote_found(quote, DOCUMENT_TEXT)  # not in the file's policy
    assert _failing(criteria, DOCS) == []


def test_ac8_quote_only_in_the_policy_fails_when_another_document_is_cited() -> None:
    criteria = _set_field(_verbatim_only(), "II.H", document=OTHER_DOC_ID)
    ii_h = _criterion(criteria, "II.H")
    assert quote_found(ii_h.text, DOCUMENT_TEXT)  # it is in the policy, but not in the document
    assert _failing(criteria, DOCS) == ["II.H"]


def test_ac8_unknown_document_is_reported_by_quote_checks() -> None:
    criteria = _set_field(_verbatim_only(), "II.H", document="no-such-document")
    assert [q.document_id for q in quote_checks(criteria) if q.criterion_id == "II.H"] == [
        "no-such-document"
    ]
    assert _failing(criteria, DOCS) == ["II.H"]


def test_ac8_fda_label_ref_quote_is_checked_against_its_label() -> None:
    data = yaml.safe_load(VALID)
    msi = data["indications"][1]["criteria"][0]
    msi["defers_to"] = "nccn"
    msi["fda_label_ref"] = {
        "document": "fda-label-x",
        "section": "1.9",
        "text": "KEYTRUDA is indicated for MSI-H colorectal cancer",
    }
    criteria = CriteriaSet.model_validate(data)
    checks = [q for q in quote_checks(criteria) if q.criterion_id == "II.H"]
    assert {(q.document_id, q.text) for q in checks} == {
        ("aetna-cpb-0890", msi["text"]),
        ("fda-label-x", "KEYTRUDA is indicated for MSI-H colorectal cancer"),
    }


# --- AC9: human_review_if is a real quote ------------------------------------------------------


def test_ac9_human_review_if_loads() -> None:
    criteria = _with_extra(
        '        human_review_if: "unless the member has a documented intolerance"\n'
    )
    assert (
        _criterion(criteria, "II.H").human_review_if
        == "unless the member has a documented intolerance"
    )
    assert _criterion(criteria, "I.B").human_review_if is None


def test_ac9_human_review_if_is_quote_checked_against_the_criterion_document() -> None:
    exception = "unless the member has a documented intolerance"
    criteria = _set_field(_verbatim_only(), "II.H", human_review_if=exception)
    checks = [q for q in quote_checks(criteria) if q.criterion_id == "II.H"]
    assert ("aetna-cpb-0890", exception) in {(q.document_id, q.text) for q in checks}
    # Not in the policy, so it fails there ...
    assert _failing(criteria, DOCS) == ["II.H"]
    # ... and passes once the criterion cites the document that says it (text moved there too).
    cited = _set_field(
        criteria,
        "II.H",
        document=OTHER_DOC_ID,
        text="A trial of a preferred product is required",
    )
    assert _failing(cited, DOCS) == []


def test_ac9_verbatim_human_review_if_passes() -> None:
    criteria = _set_field(
        _verbatim_only(),
        "II.H",
        human_review_if="disease progression while on PD-1 or PD-L1 inhibitor therapy",
    )
    assert _failing(criteria, DOCS) == []


def test_ac9_paraphrased_human_review_if_fails() -> None:
    criteria = _set_field(
        _verbatim_only(),
        "II.H",
        human_review_if="disease got worse during PD-1 or PD-L1 inhibitor therapy",
    )
    assert _failing(criteria, DOCS) == ["II.H"]


@pytest.mark.parametrize("value", ['""', '"   "'])
def test_ac9_empty_human_review_if_is_rejected_by_the_schema(value: str) -> None:
    with pytest.raises(ValidationError):
        _with_extra(f"        human_review_if: {value}\n")


def test_ac9_empty_human_review_if_rejects_the_file_in_the_store(criteria_dir: Path) -> None:
    write(criteria_dir, VALID.replace(MSI_LINE, MSI_LINE + '        human_review_if: ""\n'))
    with pytest.raises(InvalidCriteria):
        FileCriteriaStore(criteria_dir, demo_allow_unreviewed=True).load(
            "aetna-cpb-0890", "pembrolizumab"
        )


# --- AC10: caution is a reviewer note, never quote-checked -------------------------------------


CAUTION = "A patient already on therapy may be treated differently; check with the reviewer."


def test_ac10_caution_is_carried_on_the_loaded_criterion(criteria_dir: Path) -> None:
    write(criteria_dir, VALID.replace(MSI_LINE, MSI_LINE + f'        caution: "{CAUTION}"\n'))
    loaded = FileCriteriaStore(criteria_dir, demo_allow_unreviewed=True).load(
        "aetna-cpb-0890", "pembrolizumab"
    )
    assert _criterion(loaded.criteria, "II.H").caution == CAUTION
    assert _criterion(loaded.criteria, "I.B").caution is None


@pytest.mark.parametrize("value", ['""', '"   "'])
def test_ac10_empty_caution_is_rejected_by_the_schema(value: str) -> None:
    with pytest.raises(ValidationError):
        _with_extra(f"        caution: {value}\n")


def test_ac10_caution_not_in_the_policy_does_not_fail_the_quote_check() -> None:
    criteria = _set_field(_verbatim_only(), "II.H", caution=CAUTION)
    assert not quote_found(CAUTION, DOCUMENT_TEXT)
    assert CAUTION not in {q.text for q in quote_checks(criteria)}
    assert _failing(criteria, DOCS) == []


# --- The new fields also work on product rules -------------------------------------------------


def test_product_criterion_accepts_document_human_review_if_and_caution() -> None:
    rule = ProductCriterion.model_validate(
        {
            "id": "preferred-bev",
            "text": "Mvasi and Alymsys are the preferred bevacizumab products",
            "section": "Preferred products",
            "evidence_needed": ["intolerance:preferred_product"],
            "document": OTHER_DOC_ID,
            "human_review_if": "unless the member has a documented intolerance",
            "caution": CAUTION,
            "applies_to_products": ["J9035", "Q5118"],
            "preferred_products": ["Q5107", "Q5126"],
        }
    )
    assert rule.document == OTHER_DOC_ID
    assert rule.caution == CAUTION
    data = yaml.safe_load(VALID)
    data["product_criteria"] = [rule.model_dump(mode="json")]
    criteria = CriteriaSet.model_validate(data)
    product_checks = {
        (q.document_id, q.text) for q in quote_checks(criteria) if q.criterion_id == "preferred-bev"
    }
    assert product_checks == {
        (OTHER_DOC_ID, "Mvasi and Alymsys are the preferred bevacizumab products"),
        (OTHER_DOC_ID, "unless the member has a documented intolerance"),
    }


def test_ac8_an_unavailable_document_fails_every_quote_that_cites_it() -> None:
    """The contract scripts/check_criteria.py and the sync rely on: no text → no quote passes."""
    criteria = _with_extra(f"        document: {OTHER_DOC_ID}\n")
    failed = unverified_quotes(criteria, lambda document_id: None)
    assert failed == quote_checks(criteria)
